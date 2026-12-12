#include "macos_frame_bridge.hpp"
#include "frame_protocol.hpp"

#include <QTimer>
#include <QUuid>
#include <servers/bootstrap.h>
#include <array>
#include <cstddef>

namespace rl::runtime {
class MacosFrameBridge::State {
public:
    mach_port_t port = MACH_PORT_NULL;
    QByteArray name;
    QString error;
    QImage frame;
    quint64 received = 0;
    QTimer* timer = nullptr;
    bool registered = false;
    ~State() {
        if (registered) bootstrap_register(bootstrap_port, name.data(), MACH_PORT_NULL);
        if (port != MACH_PORT_NULL) mach_port_destroy(mach_task_self(), port);
    }
};

MacosFrameBridge::MacosFrameBridge(QObject* parent) : QObject(parent), state_(std::make_unique<State>()) {
    auto& s = *state_;
    s.name = retrolarium_frame::service_prefix + QUuid::createUuid().toString(QUuid::Id128).toLatin1();
    if (mach_port_allocate(mach_task_self(), MACH_PORT_RIGHT_RECEIVE, &s.port) != KERN_SUCCESS ||
        mach_port_insert_right(mach_task_self(), s.port, s.port, MACH_MSG_TYPE_MAKE_SEND) != KERN_SUCCESS) {
        s.error = QStringLiteral("Could not create the macOS playtest frame channel.");
        return;
    }
    mach_port_limits_t limits{};
    limits.mpl_qlimit = retrolarium_frame::queue_limit;
    if (mach_port_set_attributes(mach_task_self(), s.port, MACH_PORT_LIMITS_INFO,
                                 reinterpret_cast<mach_port_info_t>(&limits),
                                 MACH_PORT_LIMITS_INFO_COUNT) != KERN_SUCCESS ||
        bootstrap_register(bootstrap_port, s.name.data(), s.port) != KERN_SUCCESS) {
        s.error = QStringLiteral("Could not register the macOS playtest frame channel.");
        return;
    }
    s.registered = true;
    s.timer = new QTimer(this);
    s.timer->setInterval(16);
    connect(s.timer, &QTimer::timeout, this, &MacosFrameBridge::receive);
    s.timer->start();
}
MacosFrameBridge::~MacosFrameBridge() = default;
QString MacosFrameBridge::service() const { return state_->registered ? QString::fromLatin1(state_->name) : QString(); }
QString MacosFrameBridge::error() const { return state_->error; }
QImage MacosFrameBridge::frame() const { return state_->frame; }
quint64 MacosFrameBridge::framesReceived() const { return state_->received; }

void MacosFrameBridge::receive() {
    auto& s = *state_;
    // At most the bounded queue per tick; an emulator cannot monopolise Qt's loop.
    for (unsigned attempt = 0; attempt < retrolarium_frame::queue_limit; ++attempt) {
        alignas(retrolarium_frame::Message) std::array<std::byte, sizeof(retrolarium_frame::Message) + MAX_TRAILER_SIZE>
            buffer{};
        auto* message = reinterpret_cast<retrolarium_frame::Message*>(buffer.data());
        const auto result =
            mach_msg(&message->header, MACH_RCV_MSG | MACH_RCV_TIMEOUT, 0, buffer.size(), s.port, 0, MACH_PORT_NULL);
        if (result == MACH_RCV_TIMED_OUT) break;
        if (result != KERN_SUCCESS) {
            s.timer->stop();
            s.error = QStringLiteral("The macOS playtest frame channel failed.");
            emit failed(s.error);
            break;
        }
        const bool valid = retrolarium_frame::valid(*message);
        QImage frame;
        if (valid) {
            frame = QImage(static_cast<const uchar*>(message->pixels.address), message->width, message->height,
                           message->stride, QImage::Format_RGB32)
                        .copy();
        }
        mach_msg_destroy(&message->header);
        if (!frame.isNull()) {
            s.frame = frame;
            ++s.received;
            emit frameReady(frame);
        } else {
            s.timer->stop();
            s.error = QStringLiteral("MAME returned an invalid macOS playtest frame.");
            emit failed(s.error);
            break;
        }
    }
}
}  // namespace rl::runtime
