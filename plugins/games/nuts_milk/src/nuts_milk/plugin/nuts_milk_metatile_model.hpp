#pragma once
#include "sdk/editor_model.hpp"
#include <QJsonObject>

namespace rl::nuts_milk {
class NutsMilkSession;
class NutsMilkMetatileModel final : public sdk::CompositionModel {
    Q_OBJECT
public:
    NutsMilkMetatileModel(NutsMilkSession* session, int block);
    QString title() const override;
    QSize canvasSize() const override { return {16, 16}; }
    QImage render() const override;
    sdk::Inspection inspect() const override;
    bool setField(const QString& key, const QVariant& value, QString* error) override;
    QVector<sdk::CompositionPiece> pieces() const override;
    QString selectedPiece() const override { return QString::number(quadrant_); }
    void selectPiece(const QString& id) override;
    sdk::Library sheet() const override;
    QString currentLibraryItem() const override { return QStringLiteral("chr:%1").arg(tile_); }
    void setCurrentLibraryItem(const QString& id) override;
    bool dropItem(const QString& item, const QString& piece, QString* error) override;

private:
    QJsonObject record() const;
    QImage pattern(int tile, int palette) const;
    bool write(const QJsonObject& record, QString* error);
    NutsMilkSession* session_;
    int block_;
    int quadrant_ = 0;
    int tile_ = 0;
};
}  // namespace rl::nuts_milk
