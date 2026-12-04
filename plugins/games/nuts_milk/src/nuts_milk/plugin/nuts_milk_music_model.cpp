#include "nuts_milk/plugin/nuts_milk_music_model.hpp"

#include "nes/bundle.hpp"
#include "nuts_milk/plugin/nuts_milk_session.hpp"
#include "sdk/plugin.hpp"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonArray>
#include <QPointer>
#include <QSharedPointer>
#include <QTemporaryDir>
#include <algorithm>

namespace rl::nuts_milk {
namespace {
constexpr int kStepFrames = 9;
constexpr int kPoolBytes = 617;
const QString kMusic = QStringLiteral("music");
const QStringList kChannelIds = {QStringLiteral("pulse1"), QStringLiteral("pulse2"), QStringLiteral("triangle")};
const QStringList kChannelLabels = {QObject::tr("Pulse 1"), QObject::tr("Pulse 2"), QObject::tr("Triangle")};
const QStringList kChannelDetails = {QObject::tr("2A03 pulse timer /16 · 9-frame pitch updates"),
                                     QObject::tr("2A03 pulse timer /16 · 9-frame pitch updates"),
                                     QObject::tr("2A03 triangle timer /32 · 9-frame pitch updates")};
const QVector<QColor> kChannelColors = {QColor(90, 170, 255), QColor(244, 139, 191), QColor(118, 205, 154)};
}  // namespace

NutsMilkMusicModel::NutsMilkMusicModel(NutsMilkSession* session, QString document)
    : SequencerModel(session), session_(session), document_(std::move(document)) {
    connect(session_, &sdk::Session::contentChanged, this, [this] {
        if (previewPending_ || (session_->host() && session_->host()->audioPreviewActive())) stopPreview();
    });
}

NutsMilkMusicModel::~NutsMilkMusicModel() { stopPreview(); }

QJsonObject NutsMilkMusicModel::resource() const { return editing_ ? draft_ : session_->bundle().resource(kMusic); }

QJsonObject NutsMilkMusicModel::track(const QJsonObject& resource) const {
    const QJsonArray tracks = resource.value(QStringLiteral("tracks")).toArray();
    for (const auto& value : tracks) {
        const QJsonObject candidate = value.toObject();
        if (candidate.value(QStringLiteral("id")).toString() == document_) return candidate;
    }
    return {};
}

QString NutsMilkMusicModel::title() const { return track(resource()).value(QStringLiteral("label")).toString(); }

int NutsMilkMusicModel::channelIndex(const QString& id) const { return kChannelIds.indexOf(id); }

int NutsMilkMusicModel::noteByte(int pitch, int channel) {
    if (channel < 0 || channel >= kChannelIds.size()) return -1;
    const int basePitch = channel == 2 ? 24 : 36;
    const int encoded = pitch - basePitch;
    if (encoded < 1 || encoded > 71) return -1;
    return ((encoded / 12) << 4) | (encoded % 12);
}

int NutsMilkMusicModel::midiPitch(int value, int channel) {
    if (value == 0x81) return -1;
    if (channel < 0 || channel >= kChannelIds.size()) return -1;
    const int octave = value >> 4;
    const int note = value & 0x0f;
    if (octave > 5 || note > 11 || value == 0) return -1;
    return (channel == 2 ? 24 : 36) + octave * 12 + note;
}

sdk::Inspection NutsMilkMusicModel::inspect() const {
    sdk::Inspection result;
    result.kicker = tr("NUTS & MILK · JAPAN");
    result.title = title();
    result.note =
        tr("Fixed three-channel 2A03 score. Each step is 9 NMI frames. Byte $81 "
           "keeps the previous pitch; $00 terminates a lane. The pulse lanes stop "
           "at their terminators. The triangle lane then follows the driver’s "
           "state-selected loop. Triangle uses the 2A03 /32 timer while pulses "
           "use /16, so the same period sounds one octave lower. Per-note duration "
           "and stream length are fixed; duration editing is not supported. Listen "
           "renders a bounded host-side preview of these three score lanes with "
           "their fixed 9-frame step, nonlinear NES mixer and output filters; current "
           "unsaved pitch edits are included. It does not execute the 6502 driver. "
           "Conditional noise effects, device-specific analog tolerances and the exact "
           "frame-sequencer start phase are not modeled. Backend acceptance does not "
           "confirm audible speaker output.");
    const QJsonObject data = track(resource());
    sdk::Field steps;
    steps.key = QStringLiteral("steps");
    steps.label = tr("Fixed score steps");
    steps.type = sdk::Field::Type::ReadOnly;
    steps.value = data.value(QStringLiteral("step_count")).toInt();
    result.fields << steps;
    sdk::Field duration;
    duration.key = QStringLiteral("step_frames");
    duration.label = tr("Frames per step");
    duration.type = sdk::Field::Type::ReadOnly;
    duration.value = kStepFrames;
    result.fields << duration;
    result.engineTag = QStringLiteral("nuts-milk.audio-score.v1");
    result.engine << sdk::EngineRow{tr("Driver entry"), data.value(QStringLiteral("entry_point")).toString()};
    result.engine << sdk::EngineRow{
        tr("CPU stream"), QStringLiteral("$%1 · interleaved by 3")
                              .arg(data.value(QStringLiteral("cpu_address")).toInt(), 4, 16, QLatin1Char('0'))};
    result.engine << sdk::EngineRow{tr("Pitch table"), QStringLiteral("$F362–$F379 · 12 periods")};
    return result;
}

bool NutsMilkMusicModel::setField(const QString& key, const QVariant& value, QString* error) {
    if (key != QLatin1String("pitch") || selected_.isEmpty()) return SequencerModel::setField(key, value, error);
    int pitch = -1;
    for (int candidate = pitchMinimum(); candidate <= pitchMaximum(); ++candidate)
        if (pitchName(candidate) == value.toString()) pitch = candidate;
    if (pitch < pitchMinimum() || pitch > pitchMaximum() || noteByte(pitch, currentChannel_) < 0) {
        if (error) *error = tr("Choose a pitch supported by the 12-period table.");
        return false;
    }
    beginEdit(selected_);
    const bool changed = editNote(selected_, pitch, 0);
    endEdit();
    return changed;
}

QString NutsMilkMusicModel::statusText() const {
    if (!previewStatus_.isEmpty()) return previewStatus_;
    if (selected_.isEmpty()) return tr("Fixed 9-frame events");
    return tr("Selected %1 · fixed 9-frame events").arg(selected_);
}

void NutsMilkMusicModel::setPreviewStatus(const QString& status) {
    previewStatus_ = status;
    emit contentChanged();
}

void NutsMilkMusicModel::preview() {
    sdk::Host* host = session_->host();
    if (!host) {
        setPreviewStatus(tr("Audio preview unavailable · Studio host is closed"));
        return;
    }
    if (previewPending_) host->cancel();
    previewPending_ = false;
    host->stopAudio();
    if (host->isBusy()) {
        session_->report(sdk::Severity::Warning, QStringLiteral("audio-preview"),
                         tr("Wait for the current Studio task before rendering audio."));
        setPreviewStatus(tr("Preview waiting · Studio is busy"));
        return;
    }

    auto directory =
        QSharedPointer<QTemporaryDir>::create(QDir::tempPath() + QStringLiteral("/retrolarium-nuts-milk-audio-XXXXXX"));
    if (!directory->isValid()) {
        session_->report(sdk::Severity::Error, QStringLiteral("audio-preview"),
                         tr("Could not create a temporary audio preview directory."));
        setPreviewStatus(tr("Audio preview failed · temporary directory unavailable"));
        return;
    }
    previewDirectory_ = directory;
    const QString documentPath = QDir(directory->path()).filePath(QStringLiteral("current-music.json"));
    const QString wavPath = QDir(directory->path()).filePath(QStringLiteral("current-music.wav"));
    lastPreviewWavPath_ = wavPath;
    lastPreviewReport_ = {};
    QFile document(documentPath);
    if (!document.open(QIODevice::WriteOnly) ||
        document.write(QJsonDocument(resource()).toJson(QJsonDocument::Compact)) < 0 || !document.flush()) {
        session_->report(sdk::Severity::Error, QStringLiteral("audio-preview"),
                         tr("Could not write the transient music preview input."));
        setPreviewStatus(tr("Audio preview failed · temporary score could not be written"));
        return;
    }
    document.close();

    QString error;
    const QStringList arguments{QStringLiteral("audio"),
                                QStringLiteral("render-nuts-milk-wav"),
                                documentPath,
                                QStringLiteral("--output"),
                                wavPath,
                                QStringLiteral("--resource"),
                                kMusic,
                                QStringLiteral("--track"),
                                document_,
                                QStringLiteral("--native-preview"),
                                session_->nativePreviewPath()};
    sdk::ProcessSpec spec = host->kitCommand(arguments, session_->projectDirectory(), &error);
    if (spec.program.isEmpty()) {
        session_->report(sdk::Severity::Error, QStringLiteral("audio-preview"), error);
        setPreviewStatus(tr("Audio preview unavailable · Retrolarium Kit was not found"));
        return;
    }
    spec.label = tr("Render current %1 preview").arg(title());
    previewPending_ = true;
    setPreviewStatus(tr("Rendering current %1 · fixed score preview").arg(title()));
    QPointer<NutsMilkMusicModel> self(this);
    host->runProcess(spec, [self, directory, wavPath](const sdk::ProcessResult& result) {
        if (!self) return;
        self->previewPending_ = false;
        self->lastPreviewReport_ = QJsonDocument::fromJson(result.standardOutput).object();
        sdk::Host* currentHost = self->session_->host();
        if (result.succeeded() && QFileInfo(wavPath).isFile() && currentHost) {
            currentHost->playAudio(wavPath);
            if (currentHost->audioPreviewActive()) {
                if (currentHost->audioPreviewSilent()) {
                    self->setPreviewStatus(self->tr("Silent test preview active · no device output"));
                } else {
                    self->setPreviewStatus(self->tr("Preview sent to audio backend · speaker output is not confirmed"));
                }
            } else {
                self->session_->report(
                    sdk::Severity::Warning, QStringLiteral("audio-device"),
                    self->tr("The WAV rendered, but the Studio audio backend did not start playback."));
                self->setPreviewStatus(self->tr("WAV rendered · audio backend unavailable"));
            }
        } else if (!result.cancelled) {
            const QString reason =
                result.error.isEmpty() ? QString::fromUtf8(result.standardError).trimmed() : result.error;
            self->session_->report(sdk::Severity::Error, QStringLiteral("audio-preview"),
                                   reason.isEmpty() ? self->tr("Music preview rendering failed.") : reason);
            self->setPreviewStatus(self->tr("Audio preview failed · see Build output"));
        } else {
            self->setPreviewStatus(self->tr("Audio preview stopped"));
        }
    });
}

void NutsMilkMusicModel::stopPreview() {
    sdk::Host* host = session_ ? session_->host() : nullptr;
    if (previewPending_ && host && host->isBusy()) host->cancel();
    previewPending_ = false;
    if (host) host->stopAudio();
    if (!previewStatus_.isEmpty()) setPreviewStatus(tr("Preview stopped"));
}

bool NutsMilkMusicModel::previewLoops() const {
    sdk::Host* host = session_->host();
    return host && host->audioLoops();
}

void NutsMilkMusicModel::setPreviewLoops(bool loop) {
    if (sdk::Host* host = session_->host()) host->setAudioLoop(loop);
}

sdk::Budget NutsMilkMusicModel::budget() const {
    return {tr("Fixed audio pool · %1 / %1 bytes").arg(kPoolBytes), kPoolBytes, kPoolBytes};
}

QString NutsMilkMusicModel::chipLabel() const { return QStringLiteral("2A03 · pulse /16 · triangle /32"); }

QString NutsMilkMusicModel::pitchName(int pitch) const {
    static const char* names[] = {"C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"};
    if (pitch < 0) return tr("Rest");
    return QStringLiteral("%1%2").arg(QString::fromLatin1(names[pitch % 12])).arg(pitch / 12 - 1);
}

QVector<sdk::SequencerChannel> NutsMilkMusicModel::channels() const {
    QVector<sdk::SequencerChannel> result;
    for (int i = 0; i < kChannelIds.size(); ++i)
        result << sdk::SequencerChannel{kChannelIds.at(i), kChannelLabels.at(i), kChannelDetails.at(i),
                                        kChannelColors.at(i), false};
    return result;
}

void NutsMilkMusicModel::setCurrentChannel(int channel) {
    if (channel >= 0 && channel < kChannelIds.size() && channel != currentChannel_) {
        currentChannel_ = channel;
        emit contentChanged();
    }
}

QVector<sdk::SequencerNote> NutsMilkMusicModel::notes(int channel) const {
    QVector<sdk::SequencerNote> result;
    if (channel < 0 || channel >= kChannelIds.size()) return result;
    const QJsonObject current = track(resource());
    const QJsonArray lanes = current.value(QStringLiteral("channels")).toArray();
    if (channel >= lanes.size()) return result;
    const QJsonArray values = lanes.at(channel).toObject().value(QStringLiteral("values")).toArray();
    int prior = -1;
    for (int step = 0; step < values.size(); ++step) {
        const int value = values.at(step).toInt(-1);
        if (value == 0x81) {
            if (prior >= 0) result[prior].length += kStepFrames;
            continue;
        }
        const int pitch = midiPitch(value, channel);
        if (pitch < 0) continue;
        sdk::SequencerNote note;
        note.id = QStringLiteral("%1:%2").arg(kChannelIds.at(channel)).arg(step);
        note.start = step * kStepFrames;
        note.length = kStepFrames;
        note.pitch = pitch;
        note.pitchEditable = true;
        note.lengthEditable = false;
        result << note;
        prior = result.size() - 1;
    }
    return result;
}

void NutsMilkMusicModel::selectNote(const QString& id) {
    if (id == selected_) return;
    selected_ = id;
    const int separator = id.indexOf(QLatin1Char(':'));
    if (separator > 0) {
        const int channel = channelIndex(id.left(separator));
        if (channel >= 0) currentChannel_ = channel;
    }
    emit selectionChanged();
}

void NutsMilkMusicModel::beginEdit(const QString& id) {
    selectNote(id);
    draft_ = session_->bundle().resource(kMusic);
    editing_ = true;
}

bool NutsMilkMusicModel::editNote(const QString& id, int pitch, int length) {
    Q_UNUSED(length);
    if (!editing_) return false;
    const int separator = id.indexOf(QLatin1Char(':'));
    if (separator <= 0) return false;
    const int channel = channelIndex(id.left(separator));
    bool ok = false;
    const int step = id.mid(separator + 1).toInt(&ok);
    const int encoded = noteByte(pitch, channel);
    QJsonArray tracks = draft_.value(QStringLiteral("tracks")).toArray();
    int trackIndex = -1;
    for (int i = 0; i < tracks.size(); ++i)
        if (tracks.at(i).toObject().value(QStringLiteral("id")).toString() == document_) trackIndex = i;
    if (channel < 0 || !ok || step < 0 || trackIndex < 0 || encoded < 0) return false;
    QJsonObject selectedTrack = tracks.at(trackIndex).toObject();
    QJsonArray lanes = selectedTrack.value(QStringLiteral("channels")).toArray();
    if (channel >= lanes.size()) return false;
    QJsonObject lane = lanes.at(channel).toObject();
    QJsonArray values = lane.value(QStringLiteral("values")).toArray();
    if (step >= values.size() || values.at(step).toInt() == 0x81 || values.at(step).toInt() == encoded) return false;
    values.replace(step, encoded);
    lane.insert(QStringLiteral("values"), values);
    lanes.replace(channel, lane);
    selectedTrack.insert(QStringLiteral("channels"), lanes);
    tracks.replace(trackIndex, selectedTrack);
    draft_.insert(QStringLiteral("tracks"), tracks);
    emit contentChanged();
    return true;
}

void NutsMilkMusicModel::endEdit() {
    if (!editing_) return;
    editing_ = false;
    const QJsonObject next = draft_;
    draft_ = {};
    if (next != session_->bundle().resource(kMusic)) {
        QString error;
        session_->editBundle(
            tr("Retune %1").arg(title()), [next](nes::Bundle& bundle) { bundle.setResource(kMusic, next); }, &error);
    }
    emit contentChanged();
}

}  // namespace rl::nuts_milk
