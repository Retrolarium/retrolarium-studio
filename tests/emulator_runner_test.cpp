#include "runtime/emulator_runner.hpp"
#include "runtime/mame_config.hpp"

#include <QApplication>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QKeyEvent>
#include <QLockFile>
#include <QProcess>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QThread>
#include <QTimer>

#include <functional>
#include <iostream>

using rl::runtime::EmulatorRunner;
using rl::runtime::EmulatorSurface;
using rl::runtime::MovieRequest;
using rl::sdk::ProcessResult;
using rl::sdk::ProcessSpec;

namespace {
int failures = 0;
void expect(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAIL: " << message << '\n';
        ++failures;
    }
}
bool waitFor(const std::function<bool()>& ready, int timeout = 8000) {
    QElapsedTimer clock;
    clock.start();
    while (!ready() && clock.elapsed() < timeout) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
        QThread::msleep(1);
    }
    return ready();
}
QString python() {
    for (const auto& name : {QStringLiteral("python"), QStringLiteral("python3")}) {
        const QString executable = QStandardPaths::findExecutable(name);
        if (executable.isEmpty()) continue;
        QProcess probe;
        probe.start(executable, {QStringLiteral("-c"), QStringLiteral("print(1)")});
        if (probe.waitForFinished(5000) && probe.exitCode() == 0 && probe.exitStatus() == QProcess::NormalExit)
            return executable;
    }
    return {};
}
}  // namespace

int main(int argc, char** argv) {
#ifndef Q_OS_WIN
    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) qputenv("QT_QPA_PLATFORM", "offscreen");
#endif
    QApplication app(argc, argv);
    {
        EmulatorSurface keys;
        QStringList changes;
        QObject::connect(&keys, &EmulatorSurface::keyChanged, &app, [&](const QString& name, bool pressed) {
            changes << (pressed ? QStringLiteral("+") : QStringLiteral("-")) + name;
        });
        QKeyEvent down(QEvent::KeyPress, Qt::Key_1, Qt::NoModifier, 2, 18, 0);
        QKeyEvent up(QEvent::KeyRelease, Qt::Key_Exclam, Qt::ShiftModifier, 2, 18, 0);
        QKeyEvent tab(QEvent::KeyPress, Qt::Key_Tab, Qt::NoModifier);
        QKeyEvent backtab(QEvent::KeyRelease, Qt::Key_Backtab, Qt::ShiftModifier);
        for (auto* event : {&down, &up, &tab, &backtab}) keys.eventFilter(&keys, event);
        expect(changes == QStringList{QStringLiteral("+KEYCODE_1"), QStringLiteral("-KEYCODE_1"),
                                      QStringLiteral("+KEYCODE_TAB"), QStringLiteral("-KEYCODE_TAB")},
               "Shift does not leave a digit or Tab pressed");
        changes.clear();
#ifdef Q_OS_WIN
        constexpr quint32 scan = 0x2c;
#else
        constexpr quint32 scan = 52;
#endif
        for (int i = 0; i < 2; ++i) {
            QKeyEvent press(QEvent::KeyPress, i ? 0x0427 : 0x042F, Qt::NoModifier, scan + i, 6 + i, 0);
            QKeyEvent release(QEvent::KeyRelease, i ? Qt::Key_X : Qt::Key_Z, Qt::NoModifier, scan + i, 6 + i, 0);
            keys.eventFilter(&keys, &press);
            keys.eventFilter(&keys, &release);
        }
        expect(changes == QStringList{QStringLiteral("+KEYCODE_Z"), QStringLiteral("-KEYCODE_Z"),
                                      QStringLiteral("+KEYCODE_X"), QStringLiteral("-KEYCODE_X")},
               "physical pad keys survive layout changes");
        MovieRequest clock;
        expect(clock.secondsAt(3000) == 50, "NTSC movie time");
        clock.fps = 50;
        expect(clock.secondsAt(3000) == 60, "PAL movie time");
    }
    if (app.arguments().contains(QStringLiteral("--keys-only"))) return failures == 0 ? 0 : 1;
    if (argc != 2) return 2;
    const QString child = QFileInfo(QString::fromLocal8Bit(argv[1])).absoluteFilePath();
    const QString interpreter = python();
    if (interpreter.isEmpty()) return 77;
    QTemporaryDir temporary;
    EmulatorSurface surface;
    EmulatorRunner runner;
    runner.setSurface(&surface);
    // The fixture understands controls, not MAME's listxml command.
    rl::runtime::mame::rememberFeatures(interpreter, child, {});
    int stopped = 0;
    QObject::connect(&runner, &EmulatorRunner::stopped, &app, [&] { ++stopped; });
    const auto spec = [&](const QString& mode, const QString& ready) {
        ProcessSpec result;
        result.program = interpreter;
        result.workingDirectory = temporary.path();
        result.arguments = QStringList{child, mode, ready};
        return result;
    };
    MovieRequest movie;
    movie.mode = MovieRequest::Mode::Record;
    movie.file = temporary.filePath(QStringLiteral("record.rlmovie"));

    const QString lockPath = movie.file + QStringLiteral(".lock");
    movie.reservation = std::make_shared<QLockFile>(lockPath);
    expect(movie.reservation->tryLock(), "reserve the recording");
    runner.start(
        spec(QStringLiteral("record"), temporary.filePath(QStringLiteral("continue.ready"))),
        QStringLiteral("continue"), [](const ProcessResult&) {}, movie);
    movie.reservation.reset();
    expect(waitFor([&] { return runner.movieMode() == QLatin1String("record"); }), "record before continuing");
    QLockFile nextTake(lockPath);
    expect(!nextTake.tryLock(), "active recording stays reserved");
    runner.stopMovie();
    expect(waitFor([&] { return runner.movieMode() == QLatin1String("none"); }) && runner.isRunning() &&
               nextTake.tryLock(),
           "stop movie releases the file before game exit");
    nextTake.unlock();
    runner.stop();
    expect(waitFor([&] { return !runner.isRunning(); }), "stop game after recording");
    stopped = 0;

    const QString first = temporary.filePath(QStringLiteral("first.ready"));
    int oldCalls = 0;
    bool oldCancelled = false;
    runner.start(
        spec(QStringLiteral("record"), first), QStringLiteral("first"),
        [&](const ProcessResult& result) {
            ++oldCalls;
            oldCancelled = result.cancelled;
        },
        movie);
    expect(waitFor([&] { return QFile::exists(first) && runner.movieMode() == QLatin1String("record"); }),
           "recording starts");
    const QString second = temporary.filePath(QStringLiteral("second.ready"));
    int newCalls = 0;
    QElapsedTimer call;
    call.start();
    runner.start(spec(QStringLiteral("plain"), second), QStringLiteral("second"),
                 [&](const ProcessResult&) { ++newCalls; });
    expect(call.elapsed() < 250, "replacing a recording returns without waiting for flush or exit");
    bool heartbeat = false;
    QTimer::singleShot(0, &app, [&] { heartbeat = true; });
    expect(waitFor([&] { return QFile::exists(second) && heartbeat; }), "replacement starts and UI events run");
    expect(oldCalls == 1 && oldCancelled && stopped == 1, "old callback and stopped run exactly once");
    runner.stop();
    expect(waitFor([&] { return !runner.isRunning() && newCalls == 1; }), "replacement stops normally");

    QFile previous(movie.file);
    expect(previous.open(QIODevice::WriteOnly) && previous.write("previous") == 8, "existing movie");
    previous.close();
    movie.mode = MovieRequest::Mode::Resume;
    const QString resume = temporary.filePath(QStringLiteral("resume.ready"));
    bool resumed = false;
    runner.start(
        spec(QStringLiteral("plain"), resume), QStringLiteral("resume"), [&](const ProcessResult&) { resumed = true; },
        movie);
    expect(waitFor([&] { return QFile::exists(resume); }), "resume starts");
    runner.stop();
    expect(waitFor([&] { return resumed; }) && !runner.movieSaved(), "old movie alone does not confirm a save");

    const QString retry = temporary.filePath(QStringLiteral("retry.ready"));
    bool saved = false;
    movie.reservation = std::make_shared<QLockFile>(lockPath);
    expect(movie.reservation->tryLock(), "reserve the recording again");
    runner.start(
        spec(QStringLiteral("retry"), retry), QStringLiteral("retry"),
        [&](const ProcessResult&) { saved = runner.movieSaved(); }, movie);
    expect(waitFor([&] { return runner.movieMode() == QLatin1String("record"); }), "resume reaches recording");
    movie.reservation.reset();
    runner.stop();
    expect(waitFor([&] { return runner.phase() == EmulatorRunner::Phase::Running; }) && !saved && !nextTake.tryLock(),
           "failed save leaves the movie open");
    runner.stop();
    expect(waitFor([&] { return saved && !runner.isRunning(); }), "retry confirms a final save in this session");
    movie.mode = MovieRequest::Mode::Record;

    // A nonresponsive recording times out without blocking, and a queued
    // replacement cancelled by Stop never starts.
    const QString stalled = temporary.filePath(QStringLiteral("stall.ready"));
    int stalledCalls = 0;
    runner.start(
        spec(QStringLiteral("stall"), stalled), QStringLiteral("stall"), [&](const ProcessResult&) { ++stalledCalls; },
        movie);
    expect(waitFor([&] { return QFile::exists(stalled) && runner.movieMode() == QLatin1String("record"); }),
           "stalled recording starts");
    const QString never = temporary.filePath(QStringLiteral("never.ready"));
    int queuedCalls = 0;
    bool queuedCancelled = false;
    call.restart();
    runner.start(spec(QStringLiteral("plain"), never), QStringLiteral("queued"), [&](const ProcessResult& result) {
        ++queuedCalls;
        queuedCancelled = result.cancelled;
    });
    runner.stop();
    expect(call.elapsed() < 250, "unresponsive recording does not block stop");
    expect(queuedCalls == 1 && queuedCancelled, "queued callback receives cancellation once");
    int beats = 0;
    QTimer timer;
    timer.setInterval(10);
    QObject::connect(&timer, &QTimer::timeout, &app, [&] { ++beats; });
    timer.start();
    expect(waitFor([&] { return !runner.isRunning() && stalledCalls == 1; }),
           "unresponsive process is ended within the deadline");
    timer.stop();
    expect(beats > 20 && !QFile::exists(never), "UI stays responsive and cancelled launch cannot run later");

    // Project close drops a callback whose session is about to be destroyed.
    const QString abandoned = temporary.filePath(QStringLiteral("abandoned.ready"));
    int abandonedCalls = 0;
    runner.start(spec(QStringLiteral("plain"), abandoned), QStringLiteral("abandon"),
                 [&](const ProcessResult&) { ++abandonedCalls; });
    expect(waitFor([&] { return QFile::exists(abandoned); }), "abandoned run starts");
    call.restart();
    runner.abandon();
    expect(call.elapsed() < 250, "project close does not wait on a process");
    expect(waitFor([&] { return !runner.isRunning(); }) && abandonedCalls == 0, "old project callback is discarded");
    if (failures) return 1;
    std::cout << "emulator stop: asynchronous flush, replacement and cancellation hold\n";
    return 0;
}
