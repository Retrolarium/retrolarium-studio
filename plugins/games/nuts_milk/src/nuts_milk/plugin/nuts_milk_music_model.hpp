#pragma once

#include "sdk/editor_model.hpp"
#include <QJsonObject>
#include <QSharedPointer>
#include <QTemporaryDir>
#include <QVector>

namespace rl::nuts_milk {

class NutsMilkSession;

class NutsMilkMusicModel final : public sdk::SequencerModel {
    Q_OBJECT
public:
    NutsMilkMusicModel(NutsMilkSession* session, QString document);
    ~NutsMilkMusicModel() override;

    QString title() const override;
    bool isReadOnly() const override { return document_.startsWith(QLatin1String("noise-")); }
    sdk::Inspection inspect() const override;
    bool setField(const QString& key, const QVariant& value, QString* error) override;
    QString statusText() const override;
    sdk::Budget budget() const override;

    QString chipLabel() const override;
    QString pitchName(int pitch) const override;
    QVector<sdk::SequencerChannel> channels() const override;
    int currentChannel() const override { return currentChannel_; }
    void setCurrentChannel(int channel) override;
    QVector<sdk::SequencerNote> notes(int channel) const override;
    int pitchMinimum() const override { return 25; }
    int pitchMaximum() const override { return 107; }
    int ticksPerBar() const override { return 36; }
    bool canPreview() const override { return true; }
    void preview() override;
    void stopPreview() override;
    bool previewLoops() const override;
    void setPreviewLoops(bool loop) override;
    QString lastPreviewWavPath() const { return lastPreviewWavPath_; }
    QJsonObject lastPreviewReport() const { return lastPreviewReport_; }

    QString selectedNote() const override { return selected_; }
    void selectNote(const QString& id) override;
    void beginEdit(const QString& id) override;
    bool editNote(const QString& id, int pitch, int length) override;
    void endEdit() override;

private:
    QJsonObject resource() const;
    QJsonObject track(const QJsonObject& resource) const;
    int channelIndex(const QString& id) const;
    int physicalChannel(int channel) const;
    static int noteByte(int pitch, int channel);
    static int midiPitch(int value, int channel);
    void setPreviewStatus(const QString& status);

    NutsMilkSession* session_;
    QString document_;
    int currentChannel_ = 0;
    QString selected_;
    bool editing_ = false;
    QJsonObject draft_;
    bool previewPending_ = false;
    QString previewStatus_;
    QSharedPointer<QTemporaryDir> previewDirectory_;
    QString lastPreviewWavPath_;
    QJsonObject lastPreviewReport_;
};

}  // namespace rl::nuts_milk
