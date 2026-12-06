#pragma once

#include "sdk/editor_model.hpp"

namespace rl::nuts_milk {

class NutsMilkSession;

// A narrow editor for the fixed 48-step signed Y-motion sequence used by the
// game's two interleaved special-actor OAM configurations.
class NutsMilkMotionModel final : public sdk::CompositionModel {
    Q_OBJECT
public:
    explicit NutsMilkMotionModel(NutsMilkSession* session, QString sequence = {});

    QString title() const override;
    QSize canvasSize() const override { return sequence_.isEmpty() ? QSize(32, 128) : QSize(32, 48); }
    QRect focusRect() const override { return QRect(QPoint(0, 0), canvasSize()); }
    bool isReadOnly() const override { return !sequence_.isEmpty(); }
    QImage render() const override;
    sdk::Inspection inspect() const override;
    bool setField(const QString& key, const QVariant& value, QString* error) override;
    QVector<sdk::CompositionFrame> frames() const override;
    int currentFrame() const override { return frame_; }
    int frameDurationMs(int frame) const override;
    void setCurrentFrame(int frame) override;
    QVector<sdk::ViewOption> viewOptions() const override;
    void setViewOption(const QString& key, const QString& value) override;
    QString statusText() const override;

private:
    QJsonObject animation() const;
    QJsonObject motionResource() const;
    QJsonObject actorConfiguration() const;
    QVector<int> deltas() const;
    int motionIndex(int update) const;
    int cumulativeY() const;
    int baseTile() const;
    int attributes() const;

    NutsMilkSession* session_;
    QString sequence_;
    int frame_ = 0;
    int variant_ = 0;
};

}  // namespace rl::nuts_milk
