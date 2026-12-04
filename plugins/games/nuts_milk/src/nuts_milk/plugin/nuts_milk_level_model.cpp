#include "nuts_milk/plugin/nuts_milk_level_model.hpp"
#include "nes/bundle.hpp"
#include "nes/editors.hpp"
#include "nuts_milk/plugin/nuts_milk_session.hpp"

#include <QJsonArray>
#include <QJsonObject>
#include <QPainter>
#include <algorithm>

namespace rl::nuts_milk {
namespace {
constexpr int kWidth = 16;
constexpr int kHeight = 11;
constexpr int kCells = kWidth * kHeight;
QVector<int> effectivePalette(const nes::Bundle& bundle, int stage) {
    QVector<int> values = bundle.tableValues(QStringLiteral("main-palettes"));
    const QVector<int> stageValues = bundle.tableValues(QStringLiteral("stage-palettes"));
    const int selection = ((stage - 1) & 3) * 8;
    for (int i = 0; i < 8 && selection + i < stageValues.size() && 8 + i < values.size(); ++i) {
        values[8 + i] = stageValues[selection + i];
    }
    return values;
}
}  // namespace

NutsMilkLevelModel::NutsMilkLevelModel(NutsMilkSession* session, int stage)
    : TileMapModel(session), session_(session), stage_(stage) {
    connect(session_, &sdk::Session::contentChanged, this, &sdk::EditorModel::contentChanged);
}
QString NutsMilkLevelModel::title() const { return tr("Stage %1").arg(stage_, 2, 10, QLatin1Char('0')); }
QString NutsMilkLevelModel::startPoint() const { return title(); }
QJsonObject NutsMilkLevelModel::stageRecord() const {
    const auto stages = session_->bundle().resource(QStringLiteral("levels")).value(QStringLiteral("stages")).toArray();
    return stages.at(stage_ - 1).toObject();
}
QVector<int> NutsMilkLevelModel::grid() const {
    QVector<int> out;
    out.reserve(kCells);
    const auto rows = stageRecord().value(QStringLiteral("tiles")).toArray();
    for (const auto& rowValue : rows)
        for (const auto& value : rowValue.toArray()) out.push_back(value.toInt());
    return out;
}
sdk::Budget NutsMilkLevelModel::budget() const {
    const auto r = stageRecord();
    const int bytes = r.value(QStringLiteral("source_record")).toArray().size();
    return {tr("Original record: %1 bytes · pool budget is validated on build").arg(bytes), 0, 0};
}
sdk::Inspection NutsMilkLevelModel::inspect() const {
    sdk::Inspection out;
    out.kicker = tr("NUTS & MILK · JAPAN");
    out.title = title();
    out.note =
        tr("Terrain is packed as 4-bit RLE. Marker labels identify engine slots "
           "only; the original code does not establish their object names.");
    sdk::Field field;
    field.key = QStringLiteral("stage");
    field.label = tr("Stage index");
    field.type = sdk::Field::Type::ReadOnly;
    field.value = stage_;
    field.hint = tr("1–50");
    out.fields << field;
    const auto timerRecords =
        session_->bundle().resource(QStringLiteral("stage-timers")).value(QStringLiteral("records")).toArray();
    const int timerRecord = std::min(stage_, 6) - 1;
    field = {};
    field.key = QStringLiteral("timer_units");
    field.label = tr("Timer units");
    field.type = sdk::Field::Type::ReadOnly;
    field.value = timerRecords.at(timerRecord).toObject().value(QStringLiteral("timer_units")).toInt(-1);
    field.hint = stage_ >= 6 ? tr("Shared Stage 6+ bucket · not seconds") : tr("Not seconds");
    out.fields << field;
    const auto bonusRecords =
        session_->bundle().resource(QStringLiteral("stage-bonus-steps")).value(QStringLiteral("records")).toArray();
    const int bonusStep = bonusRecords.at(stage_ - 1).toObject().value(QStringLiteral("collectible_y_step")).toInt(-1);
    field = {};
    field.key = QStringLiteral("bonus_y_step");
    field.label = tr("Bonus collectible Y step");
    field.type = sdk::Field::Type::ReadOnly;
    field.value = bonusStep == 0 ? tr("Off") : QString::number(bonusStep);
    field.hint = tr("0=off · 1–4 Y step/update");
    out.fields << field;
    field = {};
    field.key = QStringLiteral("markers");
    field.label = tr("Object slots");
    field.type = sdk::Field::Type::ReadOnly;
    field.value = stageRecord().value(QStringLiteral("markers")).toArray().size();
    field.hint = tr("Collectible A/B counted targets; other slot names are unverified");
    out.fields << field;
    bool selectedSlotOk = false;
    const int selectedSlot = selected_.section(QLatin1Char(':'), -1).toInt(&selectedSlotOk);
    if (selectedSlotOk && selectedSlot >= 6 && selectedSlot <= 10) {
        for (const auto& markerValue : stageRecord().value(QStringLiteral("markers")).toArray()) {
            const auto marker = markerValue.toObject();
            if (marker.value(QStringLiteral("slot")).toInt(-1) != selectedSlot) continue;
            const int code = marker.value(QStringLiteral("code")).toInt(-1);
            if (code != 5 && code != 6) break;
            field = {};
            field.key = QStringLiteral("collectible_type");
            field.label = tr("Collectible type");
            field.type = sdk::Field::Type::Choice;
            field.value = code == 5 ? QStringLiteral("A") : QStringLiteral("B");
            field.choices = QStringList{QStringLiteral("A"), QStringLiteral("B")};
            field.hint = tr("Changes only this slot's A/B selector bit");
            out.fields << field;
            break;
        }
    }
    out.engineTag = QStringLiteral("nuts-milk.level-records.v1");
    out.engine << sdk::EngineRow{tr("Grid"), QStringLiteral("16 × 11")};
    out.engine << sdk::EngineRow{tr("Pool"), QStringLiteral("$F600–$FFAA · 2475 bytes")};
    out.engine << sdk::EngineRow{
        tr("Original record"),
        nes::hex(stageRecord().value(QStringLiteral("source_record")).toArray().size()) + tr(" bytes")};
    return out;
}
bool NutsMilkLevelModel::setField(const QString& key, const QVariant& value, QString* error) {
    if (key != QLatin1String("collectible_type")) return TileMapModel::setField(key, value, error);

    bool slotOk = false;
    const int slot = selected_.section(QLatin1Char(':'), -1).toInt(&slotOk);
    if (!slotOk || slot < 6 || slot > 10) {
        if (error) *error = tr("Select an existing collectible slot 6–10 first");
        return false;
    }
    const QString type = value.toString();
    if (type != QLatin1String("A") && type != QLatin1String("B")) {
        if (error) *error = tr("Collectible type must be A or B");
        return false;
    }

    const auto currentMarkers = stageRecord().value(QStringLiteral("markers")).toArray();
    QVector<QJsonObject> markers;
    markers.reserve(currentMarkers.size());
    int found = 0;
    for (const auto& markerValue : currentMarkers) {
        auto marker = markerValue.toObject();
        if (marker.value(QStringLiteral("slot")).toInt(-1) == slot) {
            const int code = marker.value(QStringLiteral("code")).toInt(-1);
            if (code != 5 && code != 6) {
                if (error) *error = tr("The selected slot is not a collectible target");
                return false;
            }
            marker.insert(QStringLiteral("code"), type == QLatin1String("B") ? 6 : 5);
            ++found;
        }
        markers.push_back(marker);
    }
    if (found != 1) {
        if (error) *error = tr("The selected collectible slot is missing or ambiguous");
        return false;
    }
    return commitMarkers(markers, tr("Set collectible type"), error);
}
QString NutsMilkLevelModel::statusText() const { return tr("Stage %1 · %2 terrain cells").arg(stage_).arg(kCells); }
QVector<sdk::Tool> NutsMilkLevelModel::tools() const {
    return {{QStringLiteral("select"), tr("Select a marker"), QStringLiteral("select")},
            {QStringLiteral("paint"), tr("Paint terrain cells"), QStringLiteral("paint")},
            {QStringLiteral("pick"), tr("Pick terrain code"), QStringLiteral("pick")}};
}
QImage NutsMilkLevelModel::render() const {
    // PPU nametable row 6 starts at y=48, but the game writes PPUSCROLL
    // ($2005) as $00,$FF: its fine-Y scroll makes that row visible at y=49.
    constexpr int kMapTop = 49;
    constexpr int kObjectOamOrigin = 48;
    constexpr int kScreenHeight = 240;
    const auto cells = grid();
    const QJsonObject& native = session_->nativePreview();
    const QJsonArray terrain = native.value(QStringLiteral("terrain")).toArray();
    const auto terrainPalette = [&terrain](int code) {
        return terrain.at(code).toObject().value(QStringLiteral("palette")).toInt();
    };
    const auto palettes = effectivePalette(session_->bundle(), stage_);
    QImage image(kWidth * 16, kScreenHeight, QImage::Format_ARGB32_Premultiplied);
    image.fill(nes::color(palettes.value(0, 0x0f)));
    const auto markers = stageRecord().value(QStringLiteral("markers")).toArray();
    QVector<bool> markerCells(kCells, false);
    QVector<int> markerCodes(kCells, 0);
    for (const auto& item : markers) {
        const auto marker = item.toObject();
        const int cell = marker.value(QStringLiteral("cell")).toInt(-1);
        if (cell >= 0 && cell < kCells) {
            markerCells[cell] = true;
            markerCodes[cell] = marker.value(QStringLiteral("code")).toInt(0);
        }
    }
    for (int cy = 0; cy < kHeight; ++cy)
        for (int cx = 0; cx < kWidth; ++cx) {
            const int cell = cy * kWidth + cx;
            // E984 overlays header markers into the decoded RAM grid; marker
            // cells render through the blank $20 background metatile.
            const int code = markerCells.at(cell) ? 0 : std::clamp(cells.value(cell), 0, 3);
            const int palette = terrainPalette(code);
            for (int sub = 0; sub < 4; ++sub) {
                const int tile = terrain.at(code).toObject().value(QStringLiteral("tiles")).toArray().at(sub).toInt();
                const auto pens = session_->bundle().tilePixels(QStringLiteral("graphics"), tile + 256);
                for (int py = 0; py < 8; ++py)
                    for (int px = 0; px < 8; ++px) {
                        const int pen = pens.value(py * 8 + px);
                        const int colorIndex = palettes.value(palette * 4 + pen, 0x0f);
                        image.setPixelColor(cx * 16 + (sub % 2) * 8 + px, kMapTop + cy * 16 + (sub / 2) * 8 + py,
                                            nes::color(colorIndex));
                    }
            }
        }

    // E3CD selects one of two code-owned PPU display lists using the stage's
    // C492 Y-step value. These nametable tiles are drawn after the RLE map and
    // before OAM sprites; their attribute palette still comes from the map.
    const auto bonusRecords =
        session_->bundle().resource(QStringLiteral("stage-bonus-steps")).value(QStringLiteral("records")).toArray();
    const int bonusStep = bonusRecords.at(stage_ - 1).toObject().value(QStringLiteral("collectible_y_step")).toInt();
    const auto drawOverlay = [&](int x, int y, int tile) {
        int terrainCode = 0;
        if (y >= kMapTop && y < kMapTop + kHeight * 16) {
            const int cell = ((y - kMapTop) / 16) * kWidth + x / 16;
            if (cell >= 0 && cell < kCells && !markerCells.at(cell)) {
                terrainCode = std::clamp(cells.value(cell), 0, 3);
            }
        }
        const int palette = terrainPalette(terrainCode);
        const auto pens = session_->bundle().tilePixels(QStringLiteral("graphics"), tile + 256);
        for (int py = 0; py < 8; ++py) {
            for (int px = 0; px < 8; ++px) {
                const int pen = pens.value(py * 8 + px);
                const int colorIndex = palettes.value(palette * 4 + pen, 0x0f);
                image.setPixelColor(x + px, y + py, nes::color(colorIndex));
            }
        }
    };
    const auto overlay = native.value(QStringLiteral("overlays"))
                             .toObject()
                             .value(bonusStep == 0 ? QStringLiteral("zero") : QStringLiteral("nonzero"))
                             .toArray();
    const int scroll = native.value(QStringLiteral("scroll_offset")).toInt();
    for (const auto& value : overlay) {
        const auto command = value.toObject();
        const int address = command.value(QStringLiteral("address")).toInt() - 0x2000;
        const auto tiles = command.value(QStringLiteral("values")).toArray();
        for (int i = 0; i < tiles.size(); ++i)
            drawOverlay(((address + i) % 32) * 8, ((address + i) / 32) * 8 + scroll, tiles.at(i).toInt());
    }

    const auto water = native.value(QStringLiteral("water_tiles")).toArray();
    const int waterTop = (native.value(QStringLiteral("water_address")).toInt() - 0x2000) / 32 * 8 + scroll;
    for (int row = 0; row < water.size(); ++row) {
        const int tile = water.at(row).toInt() + 256;
        const auto pens = session_->bundle().tilePixels(QStringLiteral("graphics"), tile);
        for (int column = 0; column < 32; ++column) {
            for (int py = 0; py < 8; ++py) {
                for (int px = 0; px < 8; ++px) {
                    const int pen = pens.value(py * 8 + px);
                    const int colorIndex = palettes.value(pen, 0x0f);
                    image.setPixelColor(column * 8 + px, waterTop + row * 8 + py, nes::color(colorIndex));
                }
            }
        }
    }

    const QJsonArray sprites = native.value(QStringLiteral("sprites")).toArray();
    for (int cell = 0; cell < kCells; ++cell) {
        if (!markerCells.at(cell)) continue;
        const int code = markerCodes.at(cell);
        if (code < 5 || code > 9) continue;

        const auto descriptor = sprites.at(code - 5).toObject();
        const auto spriteTiles = descriptor.value(QStringLiteral("tiles")).toArray();
        const int spritePalette = descriptor.value(QStringLiteral("palette")).toInt();
        const int x = (cell % kWidth) * 16;
        // E8CF derives coordinates from the metatile grid; the NES OAM Y
        // field is the visible top row minus one scanline.
        const int y = kObjectOamOrigin + (cell / kWidth) * 16 + 1;
        for (int screenPart = 0; screenPart < 4; ++screenPart) {
            const int tile = spriteTiles.at(screenPart).toInt();
            const auto pens = session_->bundle().tilePixels(QStringLiteral("graphics"), tile);
            for (int py = 0; py < 8; ++py) {
                for (int px = 0; px < 8; ++px) {
                    const int pen = pens.value(py * 8 + px);
                    if (pen == 0) continue;
                    const int colorIndex = 16 + spritePalette * 4 + pen;
                    image.setPixelColor(x + (screenPart % 2) * 8 + px, y + (screenPart / 2) * 8 + py,
                                        nes::color(palettes.value(colorIndex, 0x0f)));
                }
            }
        }
    }
    return image;
}
QVector<sdk::CellBrush> NutsMilkLevelModel::brushes() const {
    return {{0, tr("0 · code 0"), {}}, {1, tr("1 · code 1"), {}}, {2, tr("2 · code 2"), {}}, {3, tr("3 · code 3"), {}}};
}
void NutsMilkLevelModel::setCurrentBrush(int value) {
    brush_ = std::clamp(value, 0, 3);
    emit toolsChanged();
    emit selectionChanged();
}
int NutsMilkLevelModel::cellValue(QPoint cell) const {
    if (cell.x() < 0 || cell.y() < 0 || cell.x() >= kWidth || cell.y() >= kHeight) return -1;
    return grid().value(cell.y() * kWidth + cell.x(), -1);
}
bool NutsMilkLevelModel::isCellEditable(QPoint cell) const {
    return cell.x() >= 0 && cell.y() >= 0 && cell.x() < kWidth && cell.y() < kHeight;
}
void NutsMilkLevelModel::beginStroke() { stroke_ = grid(); }
bool NutsMilkLevelModel::paintCell(QPoint cell, int value) {
    if (stroke_.size() != kCells || !isCellEditable(cell) || value < 0 || value > 3) return false;
    int& at = stroke_[cell.y() * kWidth + cell.x()];
    if (at == value) return false;
    at = value;
    emit contentChanged();
    return true;
}
bool NutsMilkLevelModel::commitGrid(const QVector<int>& cells, const QString& action) {
    return session_->editBundle(
        action,
        [this, cells](nes::Bundle& b) {
            auto resource = b.resource(QStringLiteral("levels"));
            auto stages = resource.value(QStringLiteral("stages")).toArray();
            auto record = stages.at(stage_ - 1).toObject();
            QJsonArray rows;
            for (int y = 0; y < kHeight; ++y) {
                QJsonArray row;
                for (int x = 0; x < kWidth; ++x) row.append(cells.at(y * kWidth + x));
                rows.append(row);
            }
            record.insert(QStringLiteral("tiles"), rows);
            stages.replace(stage_ - 1, record);
            resource.insert(QStringLiteral("stages"), stages);
            b.setResource(QStringLiteral("levels"), resource);
        },
        nullptr);
}
void NutsMilkLevelModel::endStroke() {
    if (stroke_.size() != kCells) return;
    auto cells = stroke_;
    stroke_.clear();
    if (cells != grid()) commitGrid(cells, tr("Paint stage terrain"));
    emit contentChanged();
}
QVector<sdk::MapObject> NutsMilkLevelModel::objects() const {
    QVector<sdk::MapObject> out;
    const auto markers = stageRecord().value(QStringLiteral("markers")).toArray();
    for (const auto& item : markers) {
        const auto m = item.toObject();
        const int slot = m.value(QStringLiteral("slot")).toInt();
        const int cell = m.value(QStringLiteral("cell")).toInt();
        sdk::MapObject o;
        o.id = QStringLiteral("slot:%1").arg(slot);
        const int code = m.value(QStringLiteral("code")).toInt();
        if (code == 5 || code == 6) {
            o.label = tr("Collectible %1 · slot %2").arg(code == 5 ? QLatin1String("A") : QLatin1String("B")).arg(slot);
        } else {
            o.label = tr("Slot %1 · code %2").arg(slot).arg(code);
        }
        o.cells = QRect(cell % kWidth, cell / kWidth, 1, 1);
        o.movable = true;
        out << o;
    }
    return out;
}
void NutsMilkLevelModel::beginDrag(const QString& id) {
    dragging_ = id;
    const int slot = id.section(QLatin1Char(':'), -1).toInt();
    for (const auto& m : stageRecord().value(QStringLiteral("markers")).toArray())
        if (m.toObject().value(QStringLiteral("slot")).toInt() == slot)
            dragCell_ = m.toObject().value(QStringLiteral("cell")).toInt();
}
bool NutsMilkLevelModel::dragObject(const QString& id, QPoint p) {
    if (id != dragging_ || !isCellEditable(p)) return false;
    const int cell = p.y() * kWidth + p.x();
    if (cell == dragCell_) return false;
    dragCell_ = cell;
    return true;
}
bool NutsMilkLevelModel::commitMarkers(const QVector<QJsonObject>& markers, const QString& action, QString* error) {
    return session_->editBundle(
        action,
        [this, markers](nes::Bundle& b) {
            auto r = b.resource(QStringLiteral("levels"));
            auto ss = r.value(QStringLiteral("stages")).toArray();
            auto rec = ss.at(stage_ - 1).toObject();
            QJsonArray a;
            for (const auto& m : markers) a.append(m);
            rec.insert(QStringLiteral("markers"), a);
            ss.replace(stage_ - 1, rec);
            r.insert(QStringLiteral("stages"), ss);
            b.setResource(QStringLiteral("levels"), r);
        },
        error);
}
void NutsMilkLevelModel::endDrag() {
    if (dragging_.isEmpty() || dragCell_ < 0) {
        dragging_.clear();
        return;
    }
    const int slot = dragging_.section(QLatin1Char(':'), -1).toInt();
    QVector<QJsonObject> ms;
    for (const auto& v : stageRecord().value(QStringLiteral("markers")).toArray()) {
        auto m = v.toObject();
        if (m.value(QStringLiteral("slot")).toInt() == slot) m.insert(QStringLiteral("cell"), dragCell_);
        ms << m;
    }
    commitMarkers(ms, tr("Move stage marker"));
    dragging_.clear();
    dragCell_ = -1;
}
void NutsMilkLevelModel::selectObject(const QString& id) {
    if (selected_ == id) return;
    selected_ = id;
    emit selectionChanged();
}
}  // namespace rl::nuts_milk
