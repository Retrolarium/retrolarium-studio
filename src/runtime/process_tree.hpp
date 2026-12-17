#pragma once

#include <memory>

class QObject;
class QProcess;

namespace rl::runtime {

// A program and every process it starts, ended together. On Windows the
// program starts inside a job object: terminate() ends every process in it,
// and so does destroying the tree (the job kills its processes when its last
// handle closes). On Linux and macOS createProcess() starts a separate
// process group before exec. The group is ended even if the leader exited.
class ProcessTree final {
public:
    static QProcess* createProcess(QObject* parent);
    ProcessTree();
    ~ProcessTree();
    ProcessTree(const ProcessTree&) = delete;
    ProcessTree& operator=(const ProcessTree&) = delete;

    // Before process->start(): the program starts inside the tree (Windows
    // 10 and later), before it can start anything of its own.
    void prepare(QProcess* process);
    // After process->start(): a program that could not start inside the
    // tree joins it now.
    void started(QProcess* process);
    // Ends every process in the tree at once.
    void terminate();

private:
    struct Native;
    std::unique_ptr<Native> native_;
};

}  // namespace rl::runtime
