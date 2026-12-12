#pragma once

#include <QImage>
#include <QObject>
#include <QString>
#include <memory>

namespace rl::runtime {
// A per-run receive right; the child inherits this private bootstrap namespace.
// No screen-recording permission, global surface ID or disk frame stream.
class MacosFrameBridge final : public QObject {
    Q_OBJECT
public:
    explicit MacosFrameBridge(QObject* parent = nullptr);
    ~MacosFrameBridge() override;
    QString service() const;
    QString error() const;
    QImage frame() const;
    quint64 framesReceived() const;
signals:
    void frameReady(const QImage& frame);
    void failed(const QString& message);

private:
    class State;
    std::unique_ptr<State> state_;
    void receive();
};
}  // namespace rl::runtime
