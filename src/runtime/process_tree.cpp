// STARTUPINFOEXW and the process attribute lists need Windows Vista's API.
#if defined(_WIN32) && (!defined(_WIN32_WINNT) || _WIN32_WINNT < 0x0600)
#undef _WIN32_WINNT
#define _WIN32_WINNT 0x0600
#endif

#include "runtime/process_tree.hpp"

#include <QProcess>

#ifdef Q_OS_WIN
#include <windows.h>

#include <vector>
#else
#include <QThread>

#include <signal.h>
#include <unistd.h>
#endif

namespace rl::runtime {

#ifdef Q_OS_WIN
namespace {

struct AttributeApi {
    decltype(&InitializeProcThreadAttributeList) initialize;
    decltype(&UpdateProcThreadAttribute) update;
    decltype(&DeleteProcThreadAttributeList) destroy;
};

const AttributeApi& attributeApi() {
    static const HMODULE kernel = GetModuleHandleW(L"kernel32.dll");
    static const AttributeApi api{
        reinterpret_cast<decltype(AttributeApi::initialize)>(
            GetProcAddress(kernel, "InitializeProcThreadAttributeList")),
        reinterpret_cast<decltype(AttributeApi::update)>(GetProcAddress(kernel, "UpdateProcThreadAttribute")),
        reinterpret_cast<decltype(AttributeApi::destroy)>(GetProcAddress(kernel, "DeleteProcThreadAttributeList"))};
    return api;
}

// ProcThreadAttributeValue(ProcThreadAttributeJobList, FALSE, TRUE, FALSE),
// Windows 10 and later; older MinGW headers do not name it.
constexpr DWORD_PTR kJobListAttribute = 0x0002000D;
constexpr DWORD kExtendedStartupInfoPresent = 0x00080000;
// The exit code QProcess::kill() gives, which QProcess reports as a crash.
constexpr UINT kKilledExitCode = 0xf291;

}  // namespace

struct ProcessTree::Native {
    HANDLE job = nullptr;
    HANDLE jobList[1] = {nullptr};
    // The extended startup information CreateProcess reads; it lives until
    // QProcess::start() returns.
    STARTUPINFOEXW startup{};
    std::vector<char> attributeBuffer;
    LPPROC_THREAD_ATTRIBUTE_LIST attributes = nullptr;
    bool inJob = false;

    void releaseAttributes() {
        if (attributes) {
            attributeApi().destroy(attributes);
            attributes = nullptr;
        }
    }
};
#else
namespace {
class GroupProcess final : public QProcess {
public:
    using QProcess::QProcess;

protected:
    void setupChildProcess() override {
        // Between fork and exec only async-signal-safe calls are allowed.
        if (::setpgid(0, 0) != 0) ::_exit(127);
    }
};
}  // namespace

struct ProcessTree::Native {
    pid_t group = 0;
    QMetaObject::Connection onStarted;
};
#endif

QProcess* ProcessTree::createProcess(QObject* parent) {
#ifdef Q_OS_WIN
    return new QProcess(parent);
#else
    return new GroupProcess(parent);
#endif
}

ProcessTree::ProcessTree() : native_(new Native) {
#ifdef Q_OS_WIN
    native_->job = CreateJobObjectW(nullptr, nullptr);
    if (native_->job) {
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if (!SetInformationJobObject(native_->job, JobObjectExtendedLimitInformation, &limits, sizeof(limits))) {
            CloseHandle(native_->job);
            native_->job = nullptr;
        }
    }
#endif
}

ProcessTree::~ProcessTree() {
#ifdef Q_OS_WIN
    native_->releaseAttributes();
    if (native_->job) {
        // KILL_ON_JOB_CLOSE: whatever still runs in the tree ends here.
        CloseHandle(native_->job);
    }
#else
    QObject::disconnect(native_->onStarted);
    terminate();
#endif
}

void ProcessTree::prepare(QProcess* process) {
#ifdef Q_OS_WIN
    Native* native = native_.get();
    if (!native->job || !process) {
        return;
    }
    native->releaseAttributes();
    native->inJob = false;
    const AttributeApi& api = attributeApi();
    if (!api.initialize || !api.update || !api.destroy) return;
    SIZE_T size = 0;
    api.initialize(nullptr, 1, 0, &size);
    if (size == 0) {
        return;
    }
    native->attributeBuffer.assign(size, 0);
    native->attributes = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(native->attributeBuffer.data());
    if (!api.initialize(native->attributes, 1, 0, &size)) {
        native->attributes = nullptr;
        return;
    }
    native->jobList[0] = native->job;
    if (!api.update(native->attributes, 0, kJobListAttribute, native->jobList, sizeof(native->jobList), nullptr,
                    nullptr)) {
        // Before Windows 10: started() puts the program into the job.
        native->releaseAttributes();
        return;
    }
    // QProcess calls this from within start(), just before CreateProcess:
    // its STARTUPINFOW (with the redirected standard handles) is copied into
    // the extended one that carries the job.
    process->setCreateProcessArgumentsModifier([native](QProcess::CreateProcessArguments* arguments) {
        if (!native->attributes) {
            return;
        }
        native->startup = STARTUPINFOEXW{};
        native->startup.StartupInfo = *arguments->startupInfo;
        native->startup.StartupInfo.cb = sizeof(STARTUPINFOEXW);
        native->startup.lpAttributeList = native->attributes;
        arguments->startupInfo = &native->startup.StartupInfo;
        arguments->flags |= kExtendedStartupInfoPresent;
        native->inJob = true;
    });
#else
    native_->onStarted = QObject::connect(process, &QProcess::started, process, [this, process] { started(process); });
#endif
}

void ProcessTree::started(QProcess* process) {
#ifdef Q_OS_WIN
    Native* native = native_.get();
    if (!process) {
        return;
    }
    process->setCreateProcessArgumentsModifier({});
    native->releaseAttributes();
    if (!native->job || native->inJob || process->state() == QProcess::NotRunning) {
        return;
    }
    // Joined right after it started: a Python still starting up has not
    // started anything of its own yet.
    const HANDLE handle =
        OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, FALSE, static_cast<DWORD>(process->processId()));
    if (handle) {
        native->inJob = AssignProcessToJobObject(native->job, handle) != FALSE;
        CloseHandle(handle);
    }
#else
    if (process && process->processId() > 1) native_->group = static_cast<pid_t>(process->processId());
#endif
}

void ProcessTree::terminate() {
#ifdef Q_OS_WIN
    if (native_->job) {
        TerminateJobObject(native_->job, kKilledExitCode);
    }
#else
    const pid_t group = native_->group;
    native_->group = 0;
    if (group <= 1 || group == ::getpgrp() || ::kill(-group, SIGTERM) != 0) return;
    // QProcess reaps the direct child. Allow its helpers a bounded grace
    // period without dispatching callbacks into a closing session.
    for (int attempt = 0; attempt < 10; ++attempt) {
        if (::kill(-group, 0) != 0) return;
        QThread::msleep(10);
    }
    ::kill(-group, SIGKILL);
#endif
}

}  // namespace rl::runtime
