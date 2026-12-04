#pragma once

#include "nes/editors.hpp"
#include "sdk/kit_session.hpp"

#include <memory>

namespace rl::nuts_milk {

class NutsMilkSession final : public sdk::KitSession, public nes::BundleOwner {
    Q_OBJECT
public:
    static std::unique_ptr<NutsMilkSession> open(const sdk::ProjectFile& project, QString* error);
    sdk::Profile profile() const override;
    QVector<sdk::Kind> kinds() const override;
    QVector<sdk::DocumentGroup> documents(const QString& kind) const override;
    std::unique_ptr<sdk::EditorModel> openEditor(const QString& kind, const QString& document) override;
    bool save(QString* error) override;
    QVector<sdk::Diagnostic> diagnostics() const override { return {}; }
    bool canBuild() const override { return true; }
    void build() override;
    bool canPlay() const override { return true; }
    void play() override;
    QString selectedStart() const override;
    QString playSelectedLabel() const override;
    void playSelected() override;

    sdk::Session* bundleSession() override { return this; }
    const nes::Bundle& bundle() const override { return bundle_; }
    const nes::Bundle& savedBundle() const override { return saved_; }
    bool editBundle(const QString& text, const std::function<void(nes::Bundle&)>& change, QString* error) override;
    QVector<nes::PreviewPalette> previewPalettes(const QString& chr, bool sprites) const override;
    QVector<sdk::PaletteSample> paletteSamples(const QString& table) const override;
    QStringList paletteRowLabels(const QString& table) const override;
    const QJsonObject& nativePreview() const { return nativePreview_; }
    QString nativePreviewPath() const { return previewPath_; }

private:
    NutsMilkSession() = default;
    void setBundle(const nes::Bundle& bundle, quint64 revision);
    QString bundlePath_;
    QString previewPath_;
    QJsonObject nativePreview_;
    nes::Bundle bundle_;
    nes::Bundle saved_;
    quint64 revision_ = 0;
    quint64 nextRevision_ = 1;
    int selectedStage_ = 1;
};

}  // namespace rl::nuts_milk
