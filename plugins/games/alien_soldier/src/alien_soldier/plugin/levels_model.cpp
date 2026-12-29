#include "alien_soldier/plugin/levels_model.hpp"

#include "alien_soldier/data/sprites.hpp"
#include "alien_soldier/plugin/map_edits.hpp"
#include "alien_soldier/plugin/session.hpp"
#include "sdk/game_names.hpp"

#include <QJsonArray>
#include <QPainter>
#include <QPainterPath>
#include <QRegion>
#include <QSet>

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace rl::alien_soldier {

namespace {

const QString kObjects = QStringLiteral("objects");
const QString kChunks = QStringLiteral("chunks");
const QStringList kPlacementFields = {QStringLiteral("x"),          QStringLiteral("y"),
                                      QStringLiteral("type"),       QStringLiteral("parameter"),
                                      QStringLiteral("slot_first"), QStringLiteral("slot_limit")};
const QStringList kRecordFields = {
    QStringLiteral("camera_x"),           QStringLiteral("camera_y"),        QStringLiteral("secondary_camera_x"),
    QStringLiteral("secondary_camera_y"), QStringLiteral("player_x"),        QStringLiteral("player_y"),
    QStringLiteral("sprite_priority"),    QStringLiteral("plane_a_mode"),    QStringLiteral("plane_b_mode"),
    QStringLiteral("spawn_director"),     QStringLiteral("palette_primary"), QStringLiteral("palette_secondary")};
// Sprite positions count from 128 pixels above and left of the screen.
constexpr int kSpriteOrigin = 128;

QString hex(int value, int digits) { return QStringLiteral("$%1").arg(value, digits, 16, QLatin1Char('0')).toUpper(); }

// "p<stage>.<index>": a placement of a stage's spawn list.
QPair<int, int> placementOf(const QString& id) {
    if (!id.startsWith(QLatin1Char('p'))) return {-1, -1};
    const QStringList parts = id.mid(1).split(QLatin1Char('.'));
    if (parts.size() != 2) return {-1, -1};
    bool a = false, b = false;
    const int stage = parts.at(0).toInt(&a), index = parts.at(1).toInt(&b);
    if (!a || !b || stage < 0 || index < 0) return {-1, -1};
    return {stage, index};
}

QString placementId(int stage, int index) { return QStringLiteral("p%1.%2").arg(stage).arg(index); }

// The camera reads forward. Leave the existing order (including intentional
// reversals) intact and put a new entry after peers at the same X.
int insertByX(QJsonArray& items, const QJsonObject& item) {
    const int x = item.value(QStringLiteral("x")).toInt();
    int index = 0;
    while (index < items.size() && items.at(index).toObject().value(QStringLiteral("x")).toInt() <= x) ++index;
    items.insert(index, item);
    return index;
}

bool validPlacement(const QJsonObject& levels, const QJsonObject& item) {
    const int type = item.value(QStringLiteral("type")).toInt();
    const int first = item.value(QStringLiteral("slot_first")).toInt();
    const int limit = item.value(QStringLiteral("slot_limit")).toInt();
    const int x = item.value(QStringLiteral("x")).toInt(), y = item.value(QStringLiteral("y")).toInt();
    return x >= 0 && x < 0x7FFF && y >= 0 && y <= 0xFFFF && (type & 3) != 3 &&
           levels.value(QStringLiteral("handlers")).toObject().contains(hex(type & ~3, 1)) && first >= 0xC620 &&
           first < 0xDD00 && first <= limit && limit <= 0xDD00 && (first - 0xC620) % 0x60 == 0 &&
           (limit - first) % 0x60 == 0;
}

// The name of an object type: the game's (config/names.json, objects) or
// its handler's label.
// A controller has no pixels at its spawn point. Keep the effect recognisable
// at map scale and mark it as an editor handle, even against busy terrain.
QImage controllerMarker(const QImage& icon) {
    QImage marker(16, 16, QImage::Format_ARGB32);
    marker.fill(Qt::transparent);
    const QImage scaled = icon.scaled(marker.size(), Qt::KeepAspectRatio, Qt::FastTransformation);
    QPainter painter(&marker);
    painter.setOpacity(0.75);
    painter.drawImage((16 - scaled.width()) / 2, (16 - scaled.height()) / 2, scaled);
    painter.setOpacity(1);
    painter.fillRect(0, 0, 7, 7, QColor(0, 0, 0, 190));
    painter.setPen(QColor(160, 225, 255));
    painter.drawLine(1, 3, 5, 3);
    painter.drawLine(3, 1, 3, 5);
    return marker;
}

void drawSingle(QImage& image, QPoint origin, const QJsonObject& piece, const Documents& docs, const Scene& scene) {
    SpriteContext context;
    context.known = true;
    context.vram = scene.vram;
    context.cram = scene.cram;
    drawMapping(image, origin, QJsonArray{piece}, docs, context, context.cram, 0);
}

QString typeName(const QJsonObject& levels, int type) {
    const QString key = hex(type & ~3, 1);
    const QString handler = levels.value(QStringLiteral("handlers")).toObject().value(key).toString();
    return sdk::gameName("objects", type & ~3, handler.isEmpty() ? key : handler);
}

}  // namespace

LevelsModel::LevelsModel(AlienSoldierSession* session, int set, int stage, int arena)
    : TileMapModel(session), session_(session), set_(set), stage_(stage), arena_(arena) {
    connect(session_, &AlienSoldierSession::documentChanged, this, [this](Doc doc) {
        if (doc == Doc::Levels || doc == Doc::Maps || doc == Doc::Tiles || doc == Doc::Compressed ||
            doc == Doc::Palettes || doc == Doc::Mappings || doc == Doc::Objects || doc == Doc::Screens) {
            if (doc != Doc::Levels || libraryGeneration_ != session_->sceneGeneration()) {
                spriteVram_.clear();
                templates_.clear();
                previews_.clear();
                library_ = {};
            }
            // Indices can refer to a different object after undo or a revert.
            const auto [stage, index] = placementOf(selected_);
            if (stage >= 0 && placement(stage, index) != selectedPlacement_) selectObject({});
            emit contentChanged();
        }
    });
    connect(session_, &AlienSoldierSession::playStageChanged, this, &sdk::EditorModel::toolsChanged);
}

QVector<int> LevelsModel::stages() const {
    if (stage_ >= 0) return {stage_};
    const QVector<BlockSet> sets = session_->blockSets();
    QVector<int> shown;
    for (int stage : set_ >= 0 && set_ < sets.size() ? sets[set_].stages : QVector<int>())
        if (!session_->stageApart(stage)) shown << stage;
    return shown;
}

int LevelsModel::sceneStage() const {
    const QVector<int> shown = stages();
    return shown.isEmpty() ? 0 : shown.first();
}

const Scene& LevelsModel::baseScene() const {
    const Scene& scene = session_->stage(sceneStage());
    if (arena_ >= 0) {
        int apart = -1;
        for (std::size_t i = 0; i < scene.arenas.size(); ++i)
            if (!scene.arenaInline[i] && ++apart == arena_) return scene.arenas[i];
    }
    return scene;
}

// Match planes() and renderScene(): the first stage owns an overlap, and
// later loads cover inline arenas. Return disjoint areas for scoped Revert.
QVector<QPair<const Scene*, QRegion>> LevelsModel::chunkRegions() const {
    QVector<QPair<const Scene*, QRegion>> result;
    const QRect shown = area();
    auto add = [&result, shown](const Scene& scene, QRegion region) {
        for (auto i = scene.later.size(); i-- > 0;) {
            if (scene.laterFrom[i] > shown.right()) continue;
            const QRect range = QRect(QPoint(scene.laterFrom[i], shown.top()), shown.bottomRight());
            const QRegion part = region.intersected(range);
            if (!part.isEmpty()) result.append(qMakePair(&scene.later[i], part));
            region -= part;
        }
        for (auto i = scene.arenas.size(); i-- > 0;) {
            if (!scene.arenaInline[i]) continue;
            const QRegion part = region.intersected(scene.arenaRects[i]);
            if (!part.isEmpty()) result.append(qMakePair(&scene.arenas[i], part));
            region -= part;
        }
        if (!region.isEmpty()) result.append(qMakePair(&scene, region));
    };
    QRegion remaining(shown);
    if (stage_ < 0) {
        for (int stage : stages()) {
            QRegion own;
            for (const QRect& part : session_->stageParts(stage)) own += part;
            const QRegion visible = remaining.intersected(own);
            if (!visible.isEmpty()) add(session_->stage(stage), visible);
            remaining -= visible;
        }
    }
    if (!remaining.isEmpty()) add(baseScene(), remaining);
    return result;
}

const Scene& LevelsModel::chunkScene(QPoint at) const {
    for (const auto& part : chunkRegions())
        if (part.second.contains(at)) return *part.first;
    return baseScene();
}

QRect LevelsModel::area() const {
    if (arena_ >= 0) return session_->stageArenas(stage_).value(arena_);
    QRect united;
    for (int stage : stages()) united = united.united(session_->stageArea(stage));
    if (!united.isEmpty()) return united;
    // A stage the kit gives no area: the part of the coarse map holding chunks.
    const Scene& scene = session_->stage(sceneStage());
    QSize extent = scene.extent(0);
    if (extent.isEmpty()) extent = scene.extent(1);
    if (extent.isEmpty()) extent = QSize(320, 224);
    return QRect(QPoint(0, 0), extent);
}

QPoint LevelsModel::world(QPoint cell) const { return area().topLeft() + cell * 8; }

QString LevelsModel::title() const {
    if (arena_ >= 0) return session_->stagePartLabel(stage_, arena_ + 1);
    return stage_ >= 0 ? session_->stagePartLabel(stage_, 0)
                       : tr("%1 · whole level").arg(session_->blockSetLabel(set_));
}

QJsonObject LevelsModel::record(int stage) const {
    const QString label = session_->doc(Doc::Stages)
                              .value(QStringLiteral("scenes"))
                              .toArray()
                              .at(stage)
                              .toObject()
                              .value(QStringLiteral("record"))
                              .toString();
    const QJsonArray records = session_->doc(Doc::Levels).value(QStringLiteral("records")).toArray();
    const int index = indexOfLabel(records, label);
    return index < 0 ? QJsonObject() : records.at(index).toObject();
}

QString LevelsModel::spawnList(int stage) const { return record(stage).value(QStringLiteral("spawn_list")).toString(); }

bool LevelsModel::acceptsObjects(int stage) const {
    return stage >= 0 && arena_ < 0 && stages().contains(stage) && !session_->stageParts(stage).isEmpty() &&
           indexOfLabel(session_->doc(Doc::Levels).value(QStringLiteral("spawn_lists")).toArray(), spawnList(stage)) >=
               0;
}

bool LevelsModel::hasObjectLayer() const {
    if (layer_ != kObjects || arena_ >= 0) return false;
    for (int stage : stages())
        if (acceptsObjects(stage)) return true;
    return false;
}

QJsonArray LevelsModel::entries(int stage) const {
    const QJsonObject owner = record(stage);
    if (owner.contains(QStringLiteral("placements"))) return owner.value(QStringLiteral("placements")).toArray();
    const QJsonArray lists = session_->doc(Doc::Levels).value(QStringLiteral("spawn_lists")).toArray();
    const int at = indexOfLabel(lists, owner.value(QStringLiteral("spawn_list")).toString());
    return at < 0 ? QJsonArray() : lists.at(at).toObject().value(QStringLiteral("placements")).toArray();
}

void LevelsModel::setEntries(QJsonObject& levels, int stage, const QJsonArray& items) const {
    // Several stages point at the same terminator. Only the edited record
    // receives a private list, and deleting its last entry restores sharing.
    const QString list = spawnList(stage);
    const QJsonArray records = levels.value(QStringLiteral("records")).toArray();
    int uses = 0;
    for (const auto& value : records)
        if (value.toObject().value(QStringLiteral("spawn_list")).toString() == list) ++uses;
    const auto lists = levels.value(QStringLiteral("spawn_lists")).toArray();
    const int base = indexOfLabel(lists, list);
    const bool separate =
        uses > 1 && base >= 0 && lists.at(base).toObject().value(QStringLiteral("placements")).toArray().isEmpty();
    const QString key = separate ? QStringLiteral("records") : QStringLiteral("spawn_lists");
    QJsonArray array = levels.value(key).toArray();
    const int at = indexOfLabel(array, separate ? record(stage).value(QStringLiteral("label")).toString() : list);
    if (at < 0) throw std::runtime_error("Missing placement list");
    QJsonObject owner = array.at(at).toObject();
    if (separate && items.isEmpty()) owner.remove(QStringLiteral("placements"));
    else owner.insert(QStringLiteral("placements"), items);
    array.replace(at, owner);
    levels.insert(key, array);
}

QVector<QPair<int, int>> LevelsModel::placements() const {
    QVector<QPair<int, int>> result;
    if (arena_ >= 0) return result;
    QSet<QString> seen;
    for (int stage : stages()) {
        const QJsonObject owner = record(stage);
        const QString label = owner
                                  .value(owner.contains(QStringLiteral("placements")) ? QStringLiteral("label")
                                                                                      : QStringLiteral("spawn_list"))
                                  .toString();
        if (seen.contains(label)) continue;
        seen.insert(label);
        const int count = entries(stage).size();
        for (int index = 0; index < count; ++index) result.append({stage, index});
    }
    return result;
}

QJsonObject LevelsModel::placement(int stage, int index) const {
    const QJsonArray items = entries(stage);
    return index < 0 || index >= items.size() ? QJsonObject() : items.at(index).toObject();
}

LevelsModel::Sprite LevelsModel::spriteOf(int stage, int index) const {
    return spriteFor(spawnList(stage), index, placement(stage, index));
}

LevelsModel::Sprite LevelsModel::spriteFor(const QString& list, int index, const QJsonObject& item) const {
    // The record of the same list and index while its type and parameter
    // still match; after edits, one of the list with the same type and
    // parameter, then with the same type, then any list's.
    const int type = item.value(QStringLiteral("type")).toInt() & ~3;
    const int parameter = item.value(QStringLiteral("parameter")).toInt();
    const QJsonArray spawns = session_->doc(Doc::Objects).value(QStringLiteral("spawns")).toArray();
    QJsonObject best;
    int rank = 5;
    for (const QJsonValue& value : spawns) {
        const QJsonObject spawn = value.toObject();
        if ((spawn.value(QStringLiteral("type")).toInt() & ~3) != type) continue;
        const bool sameList = spawn.value(QStringLiteral("list")).toString() == list;
        const bool sameParameter = spawn.value(QStringLiteral("parameter")).toInt() == parameter;
        const bool sameIndex = spawn.value(QStringLiteral("index")).toInt() == index;
        const int found = sameList && sameParameter && sameIndex ? 0
                          : sameList && sameParameter            ? 1
                          : sameList                             ? 2
                          : sameParameter                        ? 3
                                                                 : 4;
        if (found < rank) {
            rank = found;
            best = spawn;
        }
    }
    if (best.isEmpty()) return {};
    return {best.value(QStringLiteral("block")).toString(), best.value(QStringLiteral("frame")).toInt(),
            best.value(QStringLiteral("attribute")).toInt()};
}

QJsonArray LevelsModel::spritePieces(const Sprite& sprite) const {
    if (sprite.frame < 0) return {};
    const QJsonArray blocks = session_->doc(Doc::Mappings).value(QStringLiteral("blocks")).toArray();
    const int at = indexOfLabel(blocks, sprite.block);
    if (at < 0) return {};
    return blocks.at(at)
        .toObject()
        .value(QStringLiteral("mappings"))
        .toArray()
        .at(sprite.frame)
        .toObject()
        .value(QStringLiteral("pieces"))
        .toArray();
}

QPoint LevelsModel::objectPosition(int stage, int index) const {
    // An object appears at its X in the world and its Y on the screen, which
    // the stage's camera start puts in the world.
    const QJsonObject item = placement(stage, index);
    return {item.value(QStringLiteral("x")).toInt(),
            session_->stageStart(stage).y() + item.value(QStringLiteral("y")).toInt() - kSpriteOrigin};
}

QImage LevelsModel::controllerIcon(const QJsonObject& recipe, int stage) const {
    const QJsonArray patterns = recipe.value(QStringLiteral("patterns")).toArray();
    const QJsonArray region = recipe.value(QStringLiteral("region")).toArray();
    if (patterns.size() == 2 || region.size() == 4) {
        const bool pair = patterns.size() == 2;
        const QPoint start = pair ? QPoint() : QPoint(region.at(0).toInt(), region.at(1).toInt());
        const QSize size = pair ? QSize(32, 64) : QSize(region.at(2).toInt(), region.at(3).toInt());
        if (size.isEmpty() || size.width() > 512 || size.height() > 512) return {};
        QImage icon(size, QImage::Format_ARGB32);
        icon.fill(Qt::transparent);
        QPainter painter(&icon);
        const Scene& whole = session_->stage(stage);
        for (int y = 0; y < size.height(); y += 32) {
            for (int x = 0; x < size.width(); x += 32) {
                // Plane regions can lie beyond a mid-stage tile load.
                const Scene& scene = whole.at(start.x() + x);
                int pattern;
                if (pair) {
                    pattern = patterns.at(y / 32).toInt(-1);
                } else {
                    const int at = scene.chunkOffset(0, start.x() + x, start.y() + y);
                    if (at < 0 || at >= scene.ram.size()) continue;
                    pattern = quint8(scene.ram.at(at));
                }
                if (pattern >= 0 && pattern < patternCount(scene, 0))
                    painter.drawImage(x, y, patternImage(scene, 0, pattern));
            }
        }
        return icon;
    }

    // Children of a generator are shown together, in back-to-front order.
    struct Part {
        Sprite sprite;
        QPoint origin;
        QJsonArray pieces;
    };
    QVector<Part> parts;
    QRect bounds;
    for (const auto& value : recipe.value(QStringLiteral("parts")).toArray()) {
        const auto part = value.toObject();
        const Sprite sprite{part.value(QStringLiteral("block")).toString(), 0,
                            part.value(QStringLiteral("attribute")).toInt()};
        const QPoint origin(part.value(QStringLiteral("x")).toInt(), part.value(QStringLiteral("y")).toInt());
        const auto pieces = spritePieces(sprite);
        for (const auto& piece : pieces)
            bounds = bounds.united(pieceRect(piece.toObject(), sprite.attribute).translated(origin));
        parts.append(Part{sprite, origin, pieces});
    }
    if (bounds.isEmpty() || bounds.width() > 512 || bounds.height() > 512) return {};
    QImage icon(bounds.size(), QImage::Format_ARGB32);
    icon.fill(Qt::transparent);
    for (const Part& part : parts) {
        const SpriteContext context = drawingContext(stage, 0, part.sprite);
        drawMapping(icon, part.origin - bounds.topLeft(), part.pieces, session_->docs(), context, context.cram, 0);
    }
    return icon;
}

LevelsModel::PlacementPreview LevelsModel::placementPreview(const QJsonObject& item) const {
    const int type = item.value(QStringLiteral("type")).toInt() & ~3;
    const auto found = previews_.constFind(type);
    if (found != previews_.constEnd()) return found.value();
    const QJsonObject recipe = session_->doc(Doc::Objects)
                                   .value(QStringLiteral("placement_previews"))
                                   .toObject()
                                   .value(hex(type, 1))
                                   .toObject();
    const int stage = recipe.value(QStringLiteral("stage")).toInt(-1);
    if (stage < 0 || stage >= session_->stageCount()) return {};
    PlacementPreview result;
    result.single = recipe.value(QStringLiteral("single")).toObject();
    if (result.single.isEmpty()) {
        result.icon = controllerIcon(recipe, stage);
    } else {
        result.bounds = pieceRect(result.single, 0);
        result.icon = QImage(result.bounds.size(), QImage::Format_ARGB32);
        result.icon.fill(Qt::transparent);
        drawSingle(result.icon, -result.bounds.topLeft(), result.single, session_->docs(), session_->stage(stage));
    }
    const QJsonArray offset = recipe.value(QStringLiteral("marker")).toArray();
    if (!result.icon.isNull() && offset.size() == 2) {
        result.marker = controllerMarker(result.icon);
        result.bounds = QRect(QPoint(offset.at(0).toInt(), offset.at(1).toInt()), result.marker.size());
    }
    previews_.insert(type, result);
    return result;
}

QRect LevelsModel::objectRect(int stage, int index) const {
    const Sprite sprite = spriteOf(stage, index);
    if (sprite.frame < 0) {
        const auto preview = placementPreview(placement(stage, index));
        if (!preview.bounds.isEmpty()) return preview.bounds;
    }
    return spriteBounds(sprite);
}

QRect LevelsModel::spriteBounds(const Sprite& sprite) const {
    QRect covered;
    for (const QJsonValue& value : spritePieces(sprite))
        covered = covered.united(pieceRect(value.toObject(), sprite.attribute));
    return covered.isEmpty() ? QRect(-8, -8, 16, 16) : covered;
}

QImage LevelsModel::planes(const QRect& shown) const {
    const int which = (planeA_ ? 1 : 0) | (planeB_ ? 2 : 0);
    if (!planes_.isNull() && planesGeneration_ == session_->sceneGeneration() && planesArea_ == shown &&
        planesShown_ == which)
        return planes_;
    QImage image = renderScene(baseScene(), shown, planeA_, planeB_, &planesHigh_);
    if (stage_ < 0) {
        // Each stage's part from its own scene: a stage that loads more
        // chunks (stage 12's boat) or swaps its maps (stage 19's factory)
        // shows them. A stage draws only what the stages before it leave.
        QPainter painter(&image);
        QPainter highPainter(&planesHigh_);
        highPainter.setCompositionMode(QPainter::CompositionMode_Source);
        QRegion covered;
        for (int stage : stages()) {
            QRegion own;
            for (const QRect& part : session_->stageParts(stage)) own += part.intersected(shown);
            const QRegion fresh = own.subtracted(covered);
            covered += own;
            if (stage == sceneStage()) continue;
            for (const QRect& part : fresh) {
                QImage high;
                painter.drawImage(part.topLeft() - shown.topLeft(),
                                  renderScene(session_->stage(stage), part, planeA_, planeB_, &high));
                highPainter.drawImage(part.topLeft() - shown.topLeft(), high);
            }
        }
    }
    planes_ = image;
    planesGeneration_ = session_->sceneGeneration();
    planesArea_ = shown;
    planesShown_ = which;
    return planes_;
}

SpriteContext LevelsModel::drawingContext(int stage, int x, const Sprite& sprite) const {
    const Scene& whole = session_->stage(stage);
    const Scene& scene = whole.at(x);
    const QString key = QStringLiteral("%1/%2/%3").arg(stage).arg(&scene == &whole ? 0 : 1).arg(sprite.block);
    auto cached = spriteVram_.find(key);
    if (cached == spriteVram_.end()) {
        QByteArray vram = scene.vram;
        const SpriteContext recorded = spriteContext(session_->docs(), sprite.block);
        if (recorded.known) {
            for (int at = 0; at + 32 <= vram.size() && at + 32 <= recorded.vram.size(); at += 32) {
                if (vram.mid(at, 32).count('\0') == 32) vram.replace(at, 32, recorded.vram.mid(at, 32));
            }
        }
        cached = spriteVram_.insert(key, vram);
    }
    SpriteContext context;
    context.known = true;
    context.attribute = sprite.attribute;
    context.vram = cached.value();
    context.cram = scene.cram;
    return context;
}

void LevelsModel::drawSprites(QImage& image, const QRect& shown) const {
    // Low-priority sprites go behind high-priority tiles, as the VDP draws
    // them: they are drawn on a layer of their own, cut by the planes' mask.
    QImage low(image.size(), QImage::Format_ARGB32);
    low.fill(Qt::transparent);
    QImage top = low;
    QVector<QPair<QPoint, QImage>> markers;
    for (const auto& [stage, index] : placements()) {
        const Sprite sprite = spriteOf(stage, index);
        const QJsonArray pieces = spritePieces(sprite);
        const QPoint position = objectPosition(stage, index);
        if (sprite.frame < 0) {
            const auto preview = placementPreview(placement(stage, index));
            const QPoint origin = position - shown.topLeft();
            if (!preview.marker.isNull()) {
                if (layer_ == kObjects) markers.append(qMakePair(origin + preview.bounds.topLeft(), preview.marker));
            } else if (!preview.single.isEmpty()) {
                const int word = preview.single.value(QStringLiteral("attributes")).toInt();
                drawSingle(word & 0x8000 ? top : low, origin, preview.single, session_->docs(),
                           session_->stage(stage).at(position.x()));
            }
            continue;
        }
        if (pieces.isEmpty()) continue;
        // Past a later load, the object draws with the tiles it brought.
        const SpriteContext context = drawingContext(stage, position.x(), sprite);
        drawMapping(sprite.attribute & 0x8000 ? top : low, position - shown.topLeft(), pieces, session_->docs(),
                    context, context.cram, 0);
    }
    if (planesHigh_.size() == low.size()) {
        QPainter painter(&low);
        painter.setCompositionMode(QPainter::CompositionMode_DestinationOut);
        painter.drawImage(0, 0, planesHigh_);
    }
    QPainter painter(&image);
    painter.drawImage(0, 0, low);
    painter.drawImage(0, 0, top);
    for (const auto& marker : markers) painter.drawImage(marker.first, marker.second);
}

bool LevelsModel::isReadOnly() const { return stage_ >= 0 && record(stage_).isEmpty(); }

QString LevelsModel::readOnlyReason() const { return tr("This stage slot applies no stage record."); }

QSize LevelsModel::gridSize() const {
    const QRect shown = area();
    return {shown.width() / 8, shown.height() / 8};
}

QVector<sdk::MapLayer> LevelsModel::layers() const { return {{kObjects, tr("Objects")}, {kChunks, tr("Chunks")}}; }

void LevelsModel::setCurrentLayer(const QString& id) {
    if (id == layer_) return;
    layer_ = id;
    selected_.clear();
    selectedPlacement_ = {};
    emit toolsChanged();
    emit selectionChanged();
}

QVector<sdk::Tool> LevelsModel::tools() const {
    if (isReadOnly()) return {{QStringLiteral("select"), tr("Select"), QStringLiteral("select")}};
    if (layer_ == kChunks) {
        return {{QStringLiteral("paint"), tr("Paint chunks"), QStringLiteral("pencil")},
                {QStringLiteral("pick"), tr("Pick a chunk"), QStringLiteral("pick")}};
    }
    if (!hasObjectLayer()) return {{QStringLiteral("select"), tr("Select"), QStringLiteral("select")}};
    return {{QStringLiteral("select"), tr("Select and move"), QStringLiteral("select")},
            {QStringLiteral("place"), tr("Place the library object"), QStringLiteral("place")},
            {QStringLiteral("remove"), tr("Remove objects"), QStringLiteral("erase")}};
}

QImage LevelsModel::render() const {
    const QRect shown = area();
    QImage image = planes(shown);
    drawSprites(image, shown);
    QPainter painter(&image);
    if (arena_ < 0) {
        // What no stage's camera covers is left out.
        QPainterPath outside;
        outside.addRect(QRectF(QPointF(0, 0), QSizeF(shown.size())));
        QPainterPath covered;
        covered.setFillRule(Qt::WindingFill);  // stages overlap by a screen
        for (int stage : stages()) {
            for (const QRect& part : session_->stageParts(stage))
                covered.addRect(QRectF(part.translated(-shown.topLeft())));
        }
        painter.fillPath(outside.subtracted(covered), QColor(0, 0, 0));
    }
    if (stage_ < 0) {
        // The level: each stage starts at a marked line with its number.
        QFont font = painter.font();
        font.setPixelSize(12);
        font.setBold(true);
        painter.setFont(font);
        for (int stage : stages()) {
            const QRect part = session_->stageArea(stage).translated(-shown.topLeft());
            if (part.isEmpty()) continue;
            const QPoint start = session_->stageStart(stage) - shown.topLeft();
            painter.setPen(QPen(QColor(255, 220, 90), 2));
            painter.drawLine(start.x(), part.top(), start.x(), part.bottom());
            painter.fillRect(QRect(start.x() + 2, std::max(part.top(), start.y()) + 2, 22, 16), QColor(0, 0, 0, 170));
            painter.drawText(QRect(start.x() + 2, std::max(part.top(), start.y()) + 2, 22, 16), Qt::AlignCenter,
                             QStringLiteral("%1").arg(stage + 1, 2, 10, QLatin1Char('0')));
        }
    }
    if (layer_ == kChunks) {
        // The 256-pixel chunk grid, on the world's chunk boundaries.
        painter.setPen(QColor(255, 255, 255, 60));
        for (int x = (256 - shown.x() % 256) % 256; x < shown.width(); x += 256)
            painter.drawLine(x, 0, x, shown.height());
        for (int y = (256 - shown.y() % 256) % 256; y < shown.height(); y += 256)
            painter.drawLine(0, y, shown.width(), y);
    }
    return image;
}

QVector<sdk::ViewOption> LevelsModel::viewOptions() const {
    sdk::ViewOption a;
    a.key = QStringLiteral("plane-a");
    a.label = tr("Plane A");
    a.toggle = true;
    a.value = planeA_ ? QStringLiteral("on") : QStringLiteral("off");
    sdk::ViewOption b;
    b.key = QStringLiteral("plane-b");
    b.label = tr("Plane B");
    b.toggle = true;
    b.value = planeB_ ? QStringLiteral("on") : QStringLiteral("off");
    return {a, b};
}

void LevelsModel::setViewOption(const QString& key, const QString& value) {
    const bool on = value == QLatin1String("on");
    if (key == QLatin1String("plane-a")) planeA_ = on;
    if (key == QLatin1String("plane-b")) planeB_ = on;
    emit toolsChanged();
    emit contentChanged();
}

QString LevelsModel::startPoint() const {
    const int stage = sceneStage();
    return stage < session_->passwordStages() ? session_->stageLabel(stage) : QString();
}

QString LevelsModel::statusText() const {
    const auto [stage, index] = placementOf(selected_);
    if (stage < 0) return title();
    return tr("%1 · object %2").arg(session_->stageLabel(stage)).arg(index);
}

// ---------------------------------------------------------------- objects

QVector<sdk::MapObject> LevelsModel::objects() const {
    QVector<sdk::MapObject> result;
    if (layer_ != kObjects) return result;
    const QRect shown = area();
    for (const auto& [stage, index] : placements()) {
        const QJsonObject item = placement(stage, index);
        // The cells the sprite covers, rounded out to whole cells.
        const QRect rect = objectRect(stage, index).translated(objectPosition(stage, index) - shown.topLeft());
        const int left = int(std::floor(rect.left() / 8.0)), top = int(std::floor(rect.top() / 8.0));
        const int right = int(std::ceil((rect.right() + 1) / 8.0));
        const int bottom = int(std::ceil((rect.bottom() + 1) / 8.0));
        sdk::MapObject object;
        object.id = placementId(stage, index);
        object.label = typeName(session_->doc(Doc::Levels), item.value(QStringLiteral("type")).toInt());
        object.cells = QRect(left, top, std::max(1, right - left), std::max(1, bottom - top));
        result.append(object);
    }
    return result;
}

void LevelsModel::selectObject(const QString& id) {
    const auto [stage, index] = placementOf(id);
    const QJsonObject item = layer_ == kObjects && acceptsObjects(stage) ? placement(stage, index) : QJsonObject();
    const QString next = item.isEmpty() ? QString() : placementId(stage, index);
    if (next == selected_ && item == selectedPlacement_) return;
    const bool toolbar = next.isEmpty() != selected_.isEmpty();
    selected_ = next;
    selectedPlacement_ = item;
    if (toolbar) emit toolsChanged();
    emit selectionChanged();
}

void LevelsModel::beginDrag(const QString& id) {
    selectObject(id);
    dragStartX_ = selectedPlacement_.value(QStringLiteral("x")).toInt();
    dragStart_ = QPoint(dragStartX_, selectedPlacement_.value(QStringLiteral("y")).toInt());
    const auto [stage, index] = placementOf(selected_);
    if (stage < 0) return;
    const QPoint top = objectRect(stage, index).topLeft() + objectPosition(stage, index) - area().topLeft();
    dragCell_ = QPoint(int(std::floor(top.x() / 8.0)), int(std::floor(top.y() / 8.0)));
    strokeBefore_ = session_->doc(Doc::Levels);
    strokeRevision_ = session_->revision(Doc::Levels);
}

bool LevelsModel::dragObject(const QString& id, QPoint topLeftCell) {
    if (id.isEmpty() || id != selected_ || strokeBefore_.isEmpty()) return false;
    const auto [stage, index] = placementOf(id);
    QJsonArray items = entries(stage);
    const QPoint position = dragStart_ + (topLeftCell - dragCell_) * 8;
    const int x = std::clamp(position.x(), 0, 0x7FFE);
    const int y = std::clamp(position.y(), 0, 0xFFFF);
    if (x == selectedPlacement_.value(QStringLiteral("x")).toInt() &&
        y == selectedPlacement_.value(QStringLiteral("y")).toInt())
        return false;
    selectedPlacement_.insert(QStringLiteral("x"), x);
    selectedPlacement_.insert(QStringLiteral("y"), y);
    items.replace(index, selectedPlacement_);
    setEntries(session_->live(Doc::Levels), stage, items);
    session_->touch(Doc::Levels);
    return true;
}

void LevelsModel::endDrag() {
    if (strokeBefore_.isEmpty()) return;
    // Keep the index stable under the pointer until the gesture is complete.
    const auto [stage, index] = placementOf(selected_);
    if (stage >= 0 && selectedPlacement_.value(QStringLiteral("x")).toInt() != dragStartX_) {
        QJsonArray items = entries(stage);
        items.removeAt(index);
        const int to = insertByX(items, selectedPlacement_);
        setEntries(session_->live(Doc::Levels), stage, items);
        selectObject(placementId(stage, to));
    }
    session_->commit(Doc::Levels, strokeBefore_, strokeRevision_, tr("Move object"));
    strokeBefore_ = {};
}

bool LevelsModel::insertObject(int stage, QJsonObject item, const QString& text, QString* error) {
    if (layer_ != kObjects || !acceptsObjects(stage) || !validPlacement(session_->doc(Doc::Levels), item)) {
        if (error) *error = tr("Invalid object position, type or slot range.");
        return false;
    }
    QJsonArray items = entries(stage);
    const int index = insertByX(items, item);
    if (!session_->edit(Doc::Levels, text, [&](QJsonObject& levels) { setEntries(levels, stage, items); }, error))
        return false;
    selectObject(placementId(stage, index));
    return true;
}

bool LevelsModel::removeObject(const QString& id, QString* error) {
    const auto placed = placementOf(id);
    if (layer_ != kObjects || !acceptsObjects(placed.first)) return false;
    QJsonArray items = entries(placed.first);
    if (placed.second < 0 || placed.second >= items.size()) return false;
    items.removeAt(placed.second);
    if (!session_->edit(
            Doc::Levels, tr("Remove object"), [&](QJsonObject& levels) { setEntries(levels, placed.first, items); },
            error))
        return false;
    selectObject({});
    return true;
}

QVector<sdk::EditorAction> LevelsModel::actions() const {
    if (selected_.isEmpty() || layer_ != kObjects) return {};
    sdk::EditorAction action;
    action.id = QStringLiteral("duplicate");
    action.label = tr("Duplicate");
    action.shortcut = QStringLiteral("Ctrl+D");
    action.tooltip = action.label + QStringLiteral(" (") + action.shortcut + QLatin1Char(')');
    return {action};
}

void LevelsModel::triggerAction(const QString& id) {
    if (id != QLatin1String("duplicate") || selected_.isEmpty()) return;
    const int stage = placementOf(selected_).first;
    QJsonObject item = selectedPlacement_;
    const int x = item.value(QStringLiteral("x")).toInt();
    const QRect bounds = session_->stageArea(stage);
    const int dx = x + 8 <= std::min(bounds.right(), 0x7FFE) ? 8 : -8;
    item.insert(QStringLiteral("x"), std::max(0, x + dx));
    insertObject(stage, item, tr("Duplicate"), nullptr);
}

void LevelsModel::prepareLibrary() const {
    if (!templates_.isEmpty() || !hasObjectLayer()) return;
    libraryGeneration_ = session_->sceneGeneration();
    library_.filterPlaceholder = tr("Search objects");
    library_.hint = tr("Other stages may use different art and palettes.");
    // Keep templates even after the last instance has been removed. Prefer
    // the local art when several stages use the same placement settings.
    const QJsonObject& original = session_->docs().tracked(Doc::Levels).original;
    const QJsonArray lists = original.value(QStringLiteral("spawn_lists")).toArray();
    const QVector<int> local = stages();
    QVector<int> order = local;
    for (int stage = 0; stage < session_->stageCount(); ++stage)
        if (!local.contains(stage)) order.append(stage);
    for (int stage : order) {
        const QString list = spawnList(stage);
        const int at = indexOfLabel(lists, list);
        if (at < 0) continue;
        const QJsonArray items = lists.at(at).toObject().value(QStringLiteral("placements")).toArray();
        for (int index = 0; index < items.size(); ++index) {
            const QJsonObject item = items.at(index).toObject();
            const int type = item.value(QStringLiteral("type")).toInt();
            const QString variant = QStringLiteral("%1/%2/%3-%4")
                                        .arg(hex(type, 2), hex(item.value(QStringLiteral("parameter")).toInt(), 4),
                                             hex(item.value(QStringLiteral("slot_first")).toInt(), 4),
                                             hex(item.value(QStringLiteral("slot_limit")).toInt(), 4));
            if (templates_.contains(variant)) continue;
            sdk::LibraryItem card;
            card.id = variant;
            card.detail = variant;
            card.group = local.contains(stage) ? tr("Current stage") : tr("Other stages");
            card.label = typeName(original, type);
            const QString name = (type & 2)   ? tr("%1 · easy only").arg(card.label)
                                 : (type & 1) ? tr("%1 · hard only").arg(card.label)
                                              : card.label;
            card.label = name;
            card.hint = QStringLiteral("%1\n%2\n%3").arg(name, session_->stageLabel(stage), variant);
            const Sprite sprite = spriteFor(list, index, item);
            const QJsonArray pieces = spritePieces(sprite);
            QRect rect = spriteBounds(sprite);
            if (sprite.frame < 0) {
                const auto preview = placementPreview(item);
                card.icon = preview.icon;
                card.placementIcon = preview.marker;
                if (!preview.bounds.isEmpty()) rect = preview.bounds;
            } else if (!pieces.isEmpty() && rect.width() <= 512 && rect.height() <= 512) {
                const SpriteContext context = drawingContext(stage, item.value(QStringLiteral("x")).toInt(), sprite);
                card.icon = QImage(rect.size(), QImage::Format_ARGB32);
                card.icon.fill(Qt::transparent);
                drawMapping(card.icon, -rect.topLeft(), pieces, session_->docs(), context, context.cram, 0);
            }
            card.cells = QSize((rect.width() + 7) / 8, (rect.height() + 7) / 8);
            templates_.insert(variant, ObjectTemplate{item, rect.topLeft()});
            library_.items.append(card);
        }
    }
}

bool LevelsModel::placeTemplate(const QString& id, QPoint cell, QString* error) {
    prepareLibrary();
    if (!templates_.contains(id)) {
        if (error) *error = tr("Pick an object from the library.");
        return false;
    }
    const auto entry = templates_.value(id);
    const QPoint position = world(cell) - entry.offset;
    int target = -1;
    if (QRect(QPoint(), gridSize()).contains(cell)) {
        for (int stage : stages()) {
            const auto parts = session_->stageParts(stage);
            if (!std::any_of(parts.begin(), parts.end(), [&](const QRect& part) { return part.contains(position); }))
                continue;
            if (target >= 0) {
                if (error) *error = tr("Stages overlap here. Open a single stage to place the object.");
                return false;
            }
            target = stage;
        }
    }
    if (!acceptsObjects(target)) {
        if (error) *error = tr("No object list here.");
        return false;
    }
    QJsonObject item = entry.placement;
    item.insert(QStringLiteral("x"), position.x());
    item.insert(QStringLiteral("y"), position.y() - session_->stageStart(target).y() + kSpriteOrigin);
    return insertObject(target, item, tr("Place object"), error);
}

// ---------------------------------------------------------------- chunks

int LevelsModel::chunkCount() const { return rl::alien_soldier::chunkCount(baseScene(), 0); }

QVector<sdk::CellBrush> LevelsModel::brushes() const {
    QVector<sdk::CellBrush> result;
    if (layer_ != kChunks) return result;
    for (int chunk = 0; chunk < chunkCount(); ++chunk)
        result.append({chunk, tr("Chunk %1").arg(hex(chunk, 2)), QColor()});
    return result;
}

void LevelsModel::setCurrentBrush(int value) {
    brush_ = value;
    emit toolsChanged();
}

sdk::Library LevelsModel::sheet() const {
    sdk::Library library;
    if (layer_ != kChunks) return library;
    const Scene& scene = baseScene();
    library.hint = tr("pick a chunk, then paint the coarse map");
    library.grid = true;
    library.columns = 4;
    library.cell = QSize(64, 64);
    for (int chunk = 0; chunk < chunkCount(); ++chunk) {
        sdk::LibraryItem item;
        item.id = QString::number(chunk);
        item.label = hex(chunk, 2);
        item.icon = chunkImage(scene, 0, chunk).scaled(64, 64, Qt::IgnoreAspectRatio, Qt::FastTransformation);
        library.items.append(item);
    }
    return library;
}

void LevelsModel::setCurrentLibraryItem(const QString& id) {
    if (layer_ == kChunks) {
        setCurrentBrush(id.toInt());
        return;
    }
    prepareLibrary();
    if (!templates_.contains(id)) return;
    picked_ = id;
    emit selectionChanged();
}

bool LevelsModel::placeObject(const QString& libraryItem, QPoint cell, QString* error) {
    if (layer_ == kObjects) return placeTemplate(libraryItem, cell, error);
    bool number = false;
    const int chunk = libraryItem.toInt(&number);
    if (layer_ != kChunks || !number) return TileMapModel::placeObject(libraryItem, cell, error);
    if (!isCellEditable(cell)) {
        if (error) *error = lockReason(cell);
        return false;
    }
    beginStroke();
    const bool painted = paintCell(cell, chunk);
    endStroke();
    setCurrentBrush(chunk);
    return painted;
}

QString LevelsModel::currentLibraryItem() const { return layer_ == kChunks ? QString::number(brush_) : picked_; }

int LevelsModel::coarseValueIndex(QPoint cell, QString* payload) const {
    const QPoint point = world(cell);
    const Scene& scene = chunkScene(point);
    const QPoint at = scene.planes[0].project(point);
    const int offset = scene.coarseOffset(0, at.x(), at.y());
    const MapValue value = mapValueAt(session_->doc(Doc::Maps), session_->doc(Doc::Screens), scene, offset);
    if (payload) *payload = value.payload;
    return value.doc == Doc::Maps ? value.index : -1;
}

int LevelsModel::cellValue(QPoint cell) const {
    const QPoint point = world(cell);
    const Scene& scene = chunkScene(point);
    const QPoint at = scene.planes[0].project(point);
    const int offset = scene.coarseOffset(0, at.x(), at.y());
    return offset < 0 || offset >= scene.ram.size() ? 0 : quint8(scene.ram.at(offset));
}

bool LevelsModel::isCellEditable(QPoint cell) const { return coarseValueIndex(cell, nullptr) >= 0; }

QString LevelsModel::lockReason(QPoint cell) const {
    QString payload;
    coarseValueIndex(cell, &payload);
    return payload.isEmpty() ? tr("No map is loaded here.") : tr("%1 is not an editable map.").arg(payload);
}

void LevelsModel::beginStroke() {
    strokeBefore_ = session_->doc(Doc::Maps);
    strokeRevision_ = session_->revision(Doc::Maps);
    overflowReported_ = false;
}

bool LevelsModel::paintCell(QPoint cell, int value) {
    const QPoint point = world(cell);
    const Scene& scene = chunkScene(point);
    const QPoint at = scene.planes[0].project(point);
    const int offset = scene.coarseOffset(0, at.x(), at.y());
    const MapValue target = mapValueAt(session_->doc(Doc::Maps), session_->doc(Doc::Screens), scene, offset);
    if (target.index < 0 || target.doc != Doc::Maps || value < 0 ||
        value >= std::max(1, rl::alien_soldier::chunkCount(scene, 0)))
        return false;
    if (cellValue(cell) == value) return true;
    try {
        setMapValue(session_->live(Doc::Maps), target, value);
    } catch (const MapOverflow& full) {
        session_->reportMapOverflow(QStringLiteral("levels"), full, &overflowReported_);
        return false;
    } catch (const std::exception&) {
        return false;
    }
    session_->touch(Doc::Maps);
    return true;
}

void LevelsModel::endStroke() { session_->commit(Doc::Maps, strokeBefore_, strokeRevision_, tr("Paint chunks")); }

// ---------------------------------------------------------------- inspector

sdk::Inspection LevelsModel::inspect() const {
    sdk::Inspection inspection;
    if (hasObjectLayer()) {
        prepareLibrary();
        inspection.library = library_;
    }
    const QJsonObject levels = session_->doc(Doc::Levels);
    const auto [placedStage, index] = placementOf(selected_);
    if (placedStage >= 0 && layer_ == kObjects) {
        const QJsonObject item = placement(placedStage, index);
        const int type = item.value(QStringLiteral("type")).toInt();
        inspection.kicker = tr("Object");
        inspection.title = typeName(levels, type);
        for (const QString& key : kPlacementFields) {
            sdk::Field field;
            field.key = key;
            field.label = key == QLatin1String("x")            ? tr("X")
                          : key == QLatin1String("y")          ? tr("Y")
                          : key == QLatin1String("type")       ? tr("Type")
                          : key == QLatin1String("parameter")  ? tr("Parameter")
                          : key == QLatin1String("slot_first") ? tr("First slot")
                                                               : tr("Last slot");
            field.type = sdk::Field::Type::Integer;
            field.value = item.value(key).toInt();
            field.minimum = 0;
            field.maximum = key == QLatin1String("x") ? 0x7FFE : 0xFFFF;
            field.monospace = true;
            if (key == QLatin1String("type")) {
                const QString name = typeName(levels, type);
                field.hint = (type & 2)   ? tr("%1 · easy only").arg(name)
                             : (type & 1) ? tr("%1 · hard only").arg(name)
                                          : name;
            }
            inspection.fields.append(field);
        }
        inspection.note =
            tr("The type picks the object's handler (a multiple of 4); bit 1 keeps it to the easy game, "
               "bit 0 to the hard one. X is in the world, Y on the screen (from 128); the object appears "
               "when the camera comes within a screen of it.");
        return inspection;
    }
    if (stage_ < 0) {
        const QVector<BlockSet> sets = session_->blockSets();
        inspection.kicker = tr("Level");
        inspection.title = session_->blockSetLabel(set_);
        if (set_ >= 0 && set_ < sets.size()) {
            const QJsonArray all = session_->doc(Doc::Stages).value(QStringLiteral("block_sets")).toArray();
            QStringList payloads;
            for (const QJsonValue& value : all.at(set_).toObject().value(QStringLiteral("payloads")).toArray())
                payloads << value.toString();
            inspection.engineTag = QStringLiteral("alien-soldier.stages.v1");
            inspection.engine = {{tr("Block set"), sets[set_].id}, {tr("Maps"), payloads.join(QStringLiteral(", "))}};
        }
        inspection.note =
            tr("The stages of a level load the same chunks and patterns and share one coarse map. Each "
               "starts at its marked line; what no stage's camera reaches is left out.");
        return inspection;
    }
    const QJsonObject stageRecord = record(stage_);
    inspection.kicker = tr("Stage");
    inspection.title = session_->stageLabel(stage_);
    for (const QString& key : kRecordFields) {
        sdk::Field field;
        field.key = key;
        field.label = key;
        field.type = sdk::Field::Type::Integer;
        field.value = stageRecord.value(key).toInt();
        field.maximum =
            key.startsWith(QLatin1String("player")) || key.startsWith(QLatin1String("palette_")) ? 0xFF : 0xFFFF;
        field.monospace = true;
        inspection.fields.append(field);
    }
    inspection.engineTag = QStringLiteral("alien-soldier.levels.v1");
    inspection.engine = {{tr("Record"), stageRecord.value(QStringLiteral("label")).toString()},
                         {tr("Objects"), spawnList(stage_)},
                         {tr("Palettes"), stageRecord.value(QStringLiteral("palette_list")).toString()}};
    inspection.note =
        tr("The stage record sets where the cameras and the player start and how its planes enter; "
           "the kit refuses values its readers do not index. The stage shows the part of the level its "
           "camera covers, from its start to the next stage's arena.");
    return inspection;
}

bool LevelsModel::setField(const QString& key, const QVariant& value, QString* error) {
    bool ok = false;
    const int number =
        value.toString().startsWith(QLatin1Char('$')) ? value.toString().mid(1).toInt(&ok, 16) : value.toInt(&ok);
    if (!ok || number < 0 || number > 0xFFFF) {
        if (error) *error = tr("A number from 0 to 65535.");
        return false;
    }
    const QPair<int, int> placed = placementOf(selected_);
    const int index = placed.second;
    if (placed.first >= 0 && kPlacementFields.contains(key)) {
        QJsonArray items = entries(placed.first);
        QJsonObject item = items.at(index).toObject();
        if (item.value(key).toInt() == number) return true;
        item.insert(key, number);
        if (!validPlacement(session_->doc(Doc::Levels), item)) {
            if (error) *error = tr("Invalid object position, type or slot range.");
            return false;
        }
        int to = index;
        if (key == QLatin1String("x")) {
            items.removeAt(index);
            to = insertByX(items, item);
        } else items.replace(index, item);
        if (!session_->edit(
                Doc::Levels, tr("Change object"), [&](QJsonObject& levels) { setEntries(levels, placed.first, items); },
                error))
            return false;
        selectObject(placementId(placed.first, to));
        return true;
    }
    if (stage_ < 0 || !kRecordFields.contains(key)) return false;
    const QString label = record(stage_).value(QStringLiteral("label")).toString();
    return session_->edit(
        Doc::Levels, tr("Change stage"),
        [&](QJsonObject& levels) {
            QJsonArray records = levels.value(QStringLiteral("records")).toArray();
            const int at = indexOfLabel(records, label);
            QJsonObject item = records.at(at).toObject();
            item.insert(key, number);
            records.replace(at, item);
            levels.insert(QStringLiteral("records"), records);
        },
        error);
}

}  // namespace rl::alien_soldier
