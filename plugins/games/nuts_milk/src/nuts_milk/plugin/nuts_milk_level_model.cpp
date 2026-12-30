#include "nuts_milk/plugin/nuts_milk_level_model.hpp"
#include "nes/bundle.hpp"
#include "nes/editors.hpp"
#include "nuts_milk/plugin/nuts_milk_session.hpp"

#include <QJsonArray>
#include <QJsonObject>
#include <QPainter>
#include <QSet>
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
    connect(session_, &sdk::Session::selectedStartChanged, this, [this] {
        emit contentChanged();
        emit toolsChanged();
    });
}
QString NutsMilkLevelModel::title() const { return tr("Stage %1").arg(stage_, 2, 10, QLatin1Char('0')); }
QString NutsMilkLevelModel::startPoint() const { return session_->selectedStart(); }
QJsonObject NutsMilkLevelModel::stageRecord() const {
    const auto stages = session_->bundle().resource(QStringLiteral("levels")).value(QStringLiteral("stages")).toArray();
    auto record = stages.at(stage_ - 1).toObject();
    if (!dragging_.isEmpty() && dragCell_ >= 0) {
        auto markers = record.value(QStringLiteral("markers")).toArray();
        for (int i = 0; i < markers.size(); ++i) {
            auto marker = markers.at(i).toObject();
            if (QStringLiteral("slot:%1").arg(marker.value(QStringLiteral("slot")).toInt()) == dragging_) {
                marker.insert(QStringLiteral("cell"), dragCell_);
                markers.replace(i, marker);
            }
        }
        record.insert(QStringLiteral("markers"), markers);
    }
    return record;
}
QVector<int> NutsMilkLevelModel::grid() const {
    if (stroke_.size() == kCells) return stroke_;
    QVector<int> out;
    out.reserve(kCells);
    const auto rows = stageRecord().value(QStringLiteral("tiles")).toArray();
    for (const auto& rowValue : rows)
        for (const auto& value : rowValue.toArray()) out.push_back(value.toInt());
    return out;
}
int NutsMilkLevelModel::freeSlots(int code) const {
    const int first = code == 8 ? 1 : code == 7 ? 4 : 6;
    const int last = code == 8 ? 4 : code == 7 ? 6 : 11;
    int used = 0;
    for (const auto& value : stageRecord().value(QStringLiteral("markers")).toArray()) {
        const int slot = value.toObject().value(QStringLiteral("slot")).toInt(-1);
        if (slot >= first && slot < last) ++used;
    }
    return last - first - used;
}
sdk::Budget NutsMilkLevelModel::budget() const {
    const int enemies = 3 - freeSlots(8), springs = 2 - freeSlots(7), fruit = 5 - freeSlots(5);
    return {tr("Objects %1 / 10 · enemies %2 / 3 · springs %3 / 2 · fruit %4 / 5")
                .arg(enemies + springs + fruit)
                .arg(enemies)
                .arg(springs)
                .arg(fruit),
            enemies + springs + fruit, 10};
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
    field.hint = tr("1 player start · 3 enemies · 2 springs · 5 shared fruit slots");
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
    out.library.hint = tr("Click the player, then click the map to set a launch-only start");
    out.library.items << sdk::LibraryItem{QStringLiteral("start"), tr("Playtest player"),
                                          tr("Does not modify the saved level"), session_->playerIcon(), QSize(1, 1)};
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
QVector<sdk::MapLayer> NutsMilkLevelModel::layers() const {
    return {{QStringLiteral("layout"), tr("Layout")}, {QStringLiteral("objects"), tr("Objects")}};
}
void NutsMilkLevelModel::setCurrentLayer(const QString& layer) {
    if ((layer != QLatin1String("layout") && layer != QLatin1String("objects")) || layer_ == layer) return;
    layer_ = layer;
    emit toolsChanged();
    emit contentChanged();
    emit selectionChanged();
}
QString NutsMilkLevelModel::currentLibraryItem() const {
    return layer_ == QLatin1String("layout") ? QStringLiteral("terrain:%1").arg(brush_) : objectItem_;
}
void NutsMilkLevelModel::setCurrentLibraryItem(const QString& item) {
    bool ok = false;
    if (item.startsWith(QLatin1String("terrain:"))) {
        const int code = item.mid(8).toInt(&ok);
        if (!ok || code < 0 || code > 3) return;
        setCurrentLayer(QStringLiteral("layout"));
        setCurrentBrush(code);
    } else {
        const int code = item.mid(4).toInt(&ok);
        if (item != QLatin1String("start") && (!item.startsWith(QLatin1String("add:")) || !ok || code < 5 || code > 8))
            return;
        setCurrentLayer(QStringLiteral("objects"));
        objectItem_ = item;
        emit selectionChanged();
    }
}
QImage NutsMilkLevelModel::libraryIcon(int code, bool sprite) const {
    const auto descriptor =
        sprite ? session_->nativePreview().value(QStringLiteral("sprites")).toArray().at(code - 5).toObject()
               : session_->bundle()
                     .resource(QStringLiteral("terrain-metatiles"))
                     .value(QStringLiteral("records"))
                     .toArray()
                     .at(code)
                     .toObject();
    const auto tiles = descriptor.value(QStringLiteral("tiles")).toArray();
    const auto palette = effectivePalette(session_->bundle(), stage_);
    const int first = (sprite ? 16 : 0) + descriptor.value(QStringLiteral("palette")).toInt() * 4;
    QImage image(16, 16, QImage::Format_ARGB32);
    image.fill(Qt::transparent);
    for (int part = 0; part < 4; ++part) {
        const auto pixels =
            session_->bundle().tilePixels(QStringLiteral("graphics"), tiles.at(part).toInt() + (sprite ? 0 : 256));
        for (int y = 0; y < 8; ++y)
            for (int x = 0; x < 8; ++x) {
                const int pen = pixels.at(y * 8 + x);
                if (!sprite || pen)
                    image.setPixelColor(part % 2 * 8 + x, part / 2 * 8 + y,
                                        nes::color(palette.value(first + pen, 0x0f)));
            }
    }
    return image;
}
sdk::Library NutsMilkLevelModel::sheet() const {
    sdk::Library library;
    library.columns = 4;
    library.cell = QSize(16, 16);
    if (layer_ == QLatin1String("layout")) {
        library.grid = true;
        library.hint = tr("Pick a block to paint; drag to place one");
        for (int code = 0; code < 4; ++code)
            library.items << sdk::LibraryItem{QStringLiteral("terrain:%1").arg(code), tr("Terrain block %1").arg(code),
                                              tr("Shared 16×16 block · edit its CHR composition in Metatiles"),
                                              libraryIcon(code, false), QSize(1, 1)};
    } else {
        library.hint = tr("3 enemies · 2 springs · 5 shared fruit slots");
        for (int code : {8, 7, 5, 6}) {
            const QString label = code == 8   ? tr("Enemy")
                                  : code == 7 ? tr("Spring")
                                  : code == 5 ? tr("Collectible A")
                                              : tr("Collectible B");
            const int free = freeSlots(code);
            QString hint = free ? tr("%1 free slots").arg(free) : tr("Full · delete an object of this type first");
            const int bonus = session_->bundle()
                                  .resource(QStringLiteral("stage-bonus-steps"))
                                  .value(QStringLiteral("records"))
                                  .toArray()
                                  .at(stage_ - 1)
                                  .toObject()
                                  .value(QStringLiteral("collectible_y_step"))
                                  .toInt();
            if (bonus && (code == 7 || code == 8)) hint += tr(" · hidden during bonus gameplay");
            library.items << sdk::LibraryItem{QStringLiteral("add:%1").arg(code), label, hint, libraryIcon(code, true),
                                              QSize(1, 1)};
        }
    }
    return library;
}
QString NutsMilkLevelModel::statusText() const { return tr("Stage %1 · %2 terrain cells").arg(stage_).arg(kCells); }
QVector<sdk::Tool> NutsMilkLevelModel::tools() const {
    if (layer_ == QLatin1String("objects"))
        return {{QStringLiteral("select"), tr("Select and move an object"), QStringLiteral("select")},
                {QStringLiteral("place"), tr("Place the selected object"), QStringLiteral("place")},
                {QStringLiteral("remove"), tr("Remove an object"), QStringLiteral("erase")}};
    return {{QStringLiteral("select"), tr("Select an object"), QStringLiteral("select")},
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
    const QJsonArray terrain =
        session_->bundle().resource(QStringLiteral("terrain-metatiles")).value(QStringLiteral("records")).toArray();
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
        const int cell = marker.value(QStringLiteral("slot")).toInt(-1) == 0 && session_->playtestCell(stage_) >= 0
                             ? session_->playtestCell(stage_)
                             : marker.value(QStringLiteral("cell")).toInt(-1);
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

    const auto hud = native.value(QStringLiteral("hud")).toObject();
    for (const auto& value : hud.value(QStringLiteral("packets")).toArray()) {
        const auto command = value.toObject();
        const int address = command.value(QStringLiteral("address")).toInt() - 0x2000;
        const auto tiles = command.value(QStringLiteral("values")).toArray();
        for (int i = 0; i < tiles.size(); ++i)
            drawOverlay(((address + i) % 32) * 8, ((address + i) / 32) * 8 + scroll, tiles.at(i).toInt());
    }
    const auto drawNumber = [&](const QString& name, int value, int digits) {
        const auto position = hud.value(name).toArray();
        if (position.size() != 2) return;
        const QString text = QStringLiteral("%1").arg(value, digits, 10, QLatin1Char('0'));
        for (int i = 0; i < text.size(); ++i)
            drawOverlay((position.at(0).toInt() + i) * 8, position.at(1).toInt() * 8 + scroll,
                        hud.value(QStringLiteral("digit_zero")).toInt() + text.at(i).digitValue());
    };
    const auto timers =
        session_->bundle().resource(QStringLiteral("stage-timers")).value(QStringLiteral("records")).toArray();
    const int timer = timers.at(std::min(stage_, 6) - 1).toObject().value(QStringLiteral("timer_units")).toInt();
    drawNumber(QStringLiteral("lives"), hud.value(QStringLiteral("initial_lives")).toInt(), 1);
    drawNumber(QStringLiteral("timer"), timer, 2);
    drawNumber(QStringLiteral("round"), stage_, 2);
    if (bonusStep != 0) drawNumber(QStringLiteral("bonus"), timer, 2);

    const auto water = native.value(QStringLiteral("water_tiles")).toArray();
    const int waterTop = (native.value(QStringLiteral("water_address")).toInt() - 0x2000) / 32 * 8 + scroll;
    for (int row = 0; row < water.size(); ++row) {
        const int tile = water.at(row).toInt() + 256;
        const auto pens = session_->bundle().tilePixels(QStringLiteral("graphics"), tile);
        for (int column = 0; column < 32; ++column) {
            for (int py = 0; py < 8; ++py) {
                // Fine Y scroll can put the last scanline below the visible frame.
                const int y = waterTop + row * 8 + py;
                if (y < 0 || y >= image.height()) continue;
                for (int px = 0; px < 8; ++px) {
                    const int pen = pens.value(py * 8 + px);
                    const int colorIndex = palettes.value(pen, 0x0f);
                    image.setPixelColor(column * 8 + px, y, nes::color(colorIndex));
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
        auto spriteTiles = descriptor.value(QStringLiteral("tiles")).toArray();
        if (bonusStep != 0 && (code == 7 || code == 8)) {
            // D545/D1E0 replace enemy and spring pieces by the native blank
            // sprite. DESIGN mode omits these writes and is not gameplay.
            const int base = native.value(QStringLiteral("bonus_hidden_tiles")).toArray().at(code == 8 ? 0 : 1).toInt();
            spriteTiles = {base, base + 1, base + 0x10, base + 0x11};
        }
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
    if (bonusStep != 0) {
        const auto target = native.value(QStringLiteral("bonus_target")).toObject();
        const int base = target.value(QStringLiteral("base")).toInt();
        const int palette = target.value(QStringLiteral("attributes")).toInt() & 3;
        for (int part = 0; part < 4; ++part) {
            const int tile = base + (part % 2) + (part / 2) * 0x10;
            const auto pens = session_->bundle().tilePixels(QStringLiteral("graphics"), tile);
            for (int py = 0; py < 8; ++py)
                for (int px = 0; px < 8; ++px) {
                    const int pen = pens.value(py * 8 + px);
                    if (pen == 0) continue;
                    image.setPixelColor(target.value(QStringLiteral("x")).toInt() + (part % 2) * 8 + px,
                                        target.value(QStringLiteral("y")).toInt() + 1 + (part / 2) * 8 + py,
                                        nes::color(palettes.value(16 + palette * 4 + pen, 0x0f)));
                }
        }
    }
    return image;
}
QVector<sdk::CellBrush> NutsMilkLevelModel::brushes() const {
    if (layer_ != QLatin1String("layout")) return {};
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
    if (layer_ != QLatin1String("layout") || stroke_.size() != kCells || !isCellEditable(cell) || value < 0 ||
        value > 3)
        return false;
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
        if (slot == 0 && session_->playtestCell(stage_) >= 0) {
            const int point = session_->playtestCell(stage_);
            o.id = QStringLiteral("start");
            o.label = tr("Playtest player · launch only");
            o.cells = QRect(point % kWidth, point / kWidth, 1, 1);
        } else o.cells = QRect(cell % kWidth, cell / kWidth, 1, 1);
        o.movable = true;
        out << o;
    }
    return out;
}
bool NutsMilkLevelModel::placeObject(const QString& item, QPoint cell, QString* error) {
    if (!isCellEditable(cell)) return false;
    const int position = cell.y() * kWidth + cell.x();
    if (item.startsWith(QLatin1String("terrain:"))) {
        bool ok = false;
        const int code = item.mid(8).toInt(&ok);
        if (!ok || code < 0 || code > 3) return false;
        auto cells = grid();
        cells[position] = code;
        return commitGrid(cells, tr("Place terrain block"));
    }
    if (item == QLatin1String("start")) {
        for (const auto& value : stageRecord().value(QStringLiteral("markers")).toArray()) {
            const auto marker = value.toObject();
            if (marker.value(QStringLiteral("slot")).toInt() != 0 &&
                marker.value(QStringLiteral("cell")).toInt() == position) {
                if (error) *error = tr("Choose a cell without another object.");
                return false;
            }
        }
        session_->setPlaytestCell(stage_, position);
        return true;
    }
    bool ok = false;
    const int code = item.mid(4).toInt(&ok);
    if (!item.startsWith(QLatin1String("add:")) || !ok || code < 5 || code > 8) return false;
    const int first = code == 8 ? 1 : code == 7 ? 4 : 6;
    const int last = code == 8 ? 4 : code == 7 ? 6 : 11;
    QVector<QJsonObject> markers;
    QSet<int> occupied;
    for (const auto& value : stageRecord().value(QStringLiteral("markers")).toArray()) {
        const auto marker = value.toObject();
        markers << marker;
        occupied.insert(marker.value(QStringLiteral("slot")).toInt());
    }
    int slot = first;
    while (slot < last && occupied.contains(slot)) ++slot;
    if (slot == last) {
        if (error)
            *error = code == 8   ? tr("All 3 enemy slots are used in this stage. Delete an enemy first.")
                     : code == 7 ? tr("All 2 spring slots are used in this stage. Delete a spring first.")
                                 : tr("All 5 fruit slots are used in this stage. Delete a fruit first; types A and B "
                                      "share these slots.");
        return false;
    }
    for (const auto& marker : markers) {
        if (marker.value(QStringLiteral("cell")).toInt() == position) {
            if (error) *error = tr("Choose a cell without another object.");
            return false;
        }
    }
    if (session_->playtestCell(stage_) == position) {
        if (error) *error = tr("Move the playtest player away from this cell first.");
        return false;
    }
    markers << QJsonObject{
        {QStringLiteral("slot"), slot}, {QStringLiteral("code"), code}, {QStringLiteral("cell"), position}};
    std::sort(markers.begin(), markers.end(), [](const QJsonObject& a, const QJsonObject& b) {
        return a.value(QStringLiteral("slot")).toInt() < b.value(QStringLiteral("slot")).toInt();
    });
    if (!commitMarkers(markers, tr("Add stage object"), error)) return false;
    selected_ = QStringLiteral("slot:%1").arg(slot);
    emit selectionChanged();
    return true;
}
bool NutsMilkLevelModel::removeObject(const QString& id, QString* error) {
    bool ok = false;
    const int slot = id.section(QLatin1Char(':'), -1).toInt(&ok);
    if (id == QLatin1String("start") || (ok && slot == 0)) {
        if (error) *error = tr("The player start must remain. Move it instead.");
        return false;
    }
    if (!id.startsWith(QLatin1String("slot:")) || !ok || slot < 1 || slot > 10) return false;
    QVector<QJsonObject> markers;
    bool found = false;
    for (const auto& value : stageRecord().value(QStringLiteral("markers")).toArray()) {
        const auto marker = value.toObject();
        if (marker.value(QStringLiteral("slot")).toInt() == slot) found = true;
        else markers << marker;
    }
    if (!found || !commitMarkers(markers, tr("Remove stage object"), error)) return false;
    selected_.clear();
    emit selectionChanged();
    return true;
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
    if (id == QLatin1String("start")) return placeObject(id, p, nullptr);
    const int cell = p.y() * kWidth + p.x();
    if (cell == dragCell_ || cell == session_->playtestCell(stage_)) return false;
    for (const auto& value : stageRecord().value(QStringLiteral("markers")).toArray()) {
        const auto marker = value.toObject();
        const QString markerId = QStringLiteral("slot:%1").arg(marker.value(QStringLiteral("slot")).toInt());
        if (markerId != id && marker.value(QStringLiteral("cell")).toInt() == cell) return false;
    }
    dragCell_ = cell;
    emit contentChanged();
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
    if (dragging_ == QLatin1String("start")) {
        dragging_.clear();
        dragCell_ = -1;
        return;
    }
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
    dragging_.clear();
    dragCell_ = -1;
    QString error;
    if (!commitMarkers(ms, tr("Move stage marker"), &error))
        session_->report(sdk::Severity::Warning, QStringLiteral("marker-move"), error);
    emit contentChanged();
}
void NutsMilkLevelModel::selectObject(const QString& id) {
    if (selected_ == id) return;
    selected_ = id;
    emit selectionChanged();
}
}  // namespace rl::nuts_milk
