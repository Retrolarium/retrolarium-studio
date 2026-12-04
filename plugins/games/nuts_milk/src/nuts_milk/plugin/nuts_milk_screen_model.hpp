#pragma once
#include "sdk/editor_model.hpp"
#include <QVector>
namespace rl::nuts_milk {
class NutsMilkSession;
class NutsMilkScreenModel final : public sdk::TileMapModel {
    Q_OBJECT
public:
    explicit NutsMilkScreenModel(NutsMilkSession* session);
    QString title() const override { return tr("Title and menu"); }
    sdk::Budget budget() const override;
    sdk::Inspection inspect() const override;
    QString statusText() const override { return tr("Title screen · fixed 369-byte PPU list"); }
    QSize gridSize() const override { return {32, 30}; }
    QSize cellSize() const override { return {8, 8}; }
    QVector<sdk::Tool> tools() const override;
    QImage render() const override;
    sdk::Library sheet() const override;
    QString currentLibraryItem() const override;
    void setCurrentLibraryItem(const QString& id) override;
    bool placeObject(const QString& libraryItem, QPoint cell, QString* error) override;
    int cellValue(QPoint cell) const override;
    bool isCellEditable(QPoint cell) const override;
    QString lockReason(QPoint cell) const override;

private:
    QVector<int> cells() const;
    QVector<int> attributes() const;
    bool commitCell(int index, int tile, QString* error);
    NutsMilkSession* session_;
    int selectedTile_ = 0x33;
};
}  // namespace rl::nuts_milk
