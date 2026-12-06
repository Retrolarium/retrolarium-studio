#pragma once

#include "sdk/editor_model.hpp"

#include <QVector>

namespace rl::nuts_milk {
class NutsMilkSession;

// Editable 16x11 terrain and fixed engine marker slots for one Japan stage.
class NutsMilkLevelModel final : public sdk::TileMapModel {
    Q_OBJECT
public:
    NutsMilkLevelModel(NutsMilkSession* session, int stage);
    QString title() const override;
    QString startPoint() const override;
    QString startLibraryItem() const override { return QStringLiteral("start"); }
    QString currentLibraryItem() const override;
    void setCurrentLibraryItem(const QString& item) override;
    sdk::Library sheet() const override;
    QVector<sdk::MapLayer> layers() const override;
    QString currentLayer() const override { return layer_; }
    void setCurrentLayer(const QString& layer) override;
    bool placeObject(const QString& item, QPoint cell, QString* error) override;
    bool removeObject(const QString& id, QString* error) override;
    sdk::Budget budget() const override;
    sdk::Inspection inspect() const override;
    bool setField(const QString& key, const QVariant& value, QString* error) override;
    QString statusText() const override;
    QSize gridSize() const override { return {16, 11}; }
    QSize cellSize() const override { return {16, 16}; }
    QMargins renderMargins() const override { return {0, 49, 0, 15}; }
    QVector<sdk::Tool> tools() const override;
    QImage render() const override;
    QVector<sdk::CellBrush> brushes() const override;
    int currentBrush() const override { return brush_; }
    void setCurrentBrush(int value) override;
    int cellValue(QPoint cell) const override;
    bool isCellEditable(QPoint cell) const override;
    void beginStroke() override;
    bool paintCell(QPoint cell, int value) override;
    void endStroke() override;
    QVector<sdk::MapObject> objects() const override;
    void beginDrag(const QString& id) override;
    bool dragObject(const QString& id, QPoint topLeftCell) override;
    void endDrag() override;
    QString selectedObject() const override { return selected_; }
    void selectObject(const QString& id) override;

private:
    QVector<int> grid() const;
    QJsonObject stageRecord() const;
    bool commitGrid(const QVector<int>& cells, const QString& action);
    bool commitMarkers(const QVector<QJsonObject>& markers, const QString& action, QString* error = nullptr);
    int freeSlots(int code) const;
    QImage libraryIcon(int code, bool sprite) const;
    NutsMilkSession* session_;
    int stage_;
    int brush_ = 1;
    QString layer_ = QStringLiteral("layout");
    QString objectItem_;
    QVector<int> stroke_;
    QString selected_;
    QString dragging_;
    int dragCell_ = -1;
};
}  // namespace rl::nuts_milk
