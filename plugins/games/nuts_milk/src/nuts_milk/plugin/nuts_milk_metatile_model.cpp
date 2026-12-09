#include "nuts_milk/plugin/nuts_milk_metatile_model.hpp"
#include "nuts_milk/plugin/nuts_milk_session.hpp"
#include "nes/palette.hpp"
#include <QJsonArray>
#include <QPainter>

namespace rl::nuts_milk {
namespace {
const char* const corners[] = {"Top left", "Top right", "Bottom left", "Bottom right"};
}
NutsMilkMetatileModel::NutsMilkMetatileModel(NutsMilkSession* session, int block)
    : CompositionModel(session), session_(session), block_(block) {
    connect(session_, &sdk::Session::contentChanged, this, &sdk::EditorModel::contentChanged);
    connect(session_, &sdk::Session::contentChanged, this, &sdk::EditorModel::selectionChanged);
}
QString NutsMilkMetatileModel::title() const { return tr("Terrain block %1").arg(block_); }
QJsonObject NutsMilkMetatileModel::record() const {
    return session_->bundle()
        .resource(QStringLiteral("terrain-metatiles"))
        .value(QStringLiteral("records"))
        .toArray()
        .at(block_)
        .toObject();
}
QImage NutsMilkMetatileModel::pattern(int tile, int palette) const {
    QImage image(8, 8, QImage::Format_ARGB32);
    image.fill(0xff606060U);
    const auto palettes = session_->previewPalettes(QStringLiteral("graphics"), false);
    const int paletteIndex = ((session_->selectedStage() - 1) & 3) * 4 + palette;
    if (palette < 0 || palette > 3 || paletteIndex < 0 || paletteIndex >= palettes.size() || tile < 0 || tile > 255)
        return image;
    const auto colors = palettes.at(paletteIndex).values;
    const auto main = session_->bundle().tableValues(QStringLiteral("main-palettes"));
    if (colors.size() != 4 || main.isEmpty()) return image;
    const auto pixels = session_->bundle().tilePixels(QStringLiteral("graphics"), 256 + tile);
    const int backdrop = main.at(0);
    for (int y = 0; y < 8; ++y)
        for (int x = 0; x < 8; ++x) {
            const int pen = pixels.at(y * 8 + x);
            image.setPixel(x, y, 0xff000000U | nes::masterColor(pen ? colors.at(pen) : backdrop));
        }
    return image;
}
QImage NutsMilkMetatileModel::render() const {
    const auto data = record();
    const auto tiles = data.value(QStringLiteral("tiles")).toArray();
    QImage image(16, 16, QImage::Format_ARGB32);
    QPainter painter(&image);
    for (int i = 0; i < 4; ++i)
        painter.drawImage(QPoint((i % 2) * 8, (i / 2) * 8),
                          pattern(tiles.at(i).toInt(-1), data.value(QStringLiteral("palette")).toInt(-1)));
    return image;
}
sdk::Inspection NutsMilkMetatileModel::inspect() const {
    sdk::Inspection result;
    result.kicker = tr("NES · 16×16 terrain metatile");
    result.title = title();
    result.note = tr("Changes apply to this block in every stage. CHR indexes refer to the background bank. Colours "
                     "preview Stage %1; collision behaviour stays attached to the terrain code.")
                      .arg(session_->selectedStage());
    const auto data = record();
    const auto tiles = data.value(QStringLiteral("tiles")).toArray();
    for (int i = 0; i < 4; ++i) {
        sdk::Field field;
        field.key = QStringLiteral("tile_%1").arg(i);
        field.label = tr(corners[i]);
        field.type = sdk::Field::Type::Integer;
        field.value = tiles.at(i).toInt();
        field.minimum = 0;
        field.maximum = 255;
        field.hint = nes::hex(tiles.at(i).toInt());
        result.fields << field;
    }
    sdk::Field palette;
    palette.key = QStringLiteral("palette");
    palette.label = tr("Background palette");
    palette.type = sdk::Field::Type::Choice;
    for (int i = 0; i < 4; ++i) palette.choices << tr("BG %1").arg(i);
    palette.value = palette.choices.value(data.value(QStringLiteral("palette")).toInt(-1));
    result.fields << palette;
    return result;
}
bool NutsMilkMetatileModel::write(const QJsonObject& data, QString* error) {
    const int block = block_;
    return session_->editBundle(
        tr("Edit terrain block %1").arg(block),
        [block, data](nes::Bundle& bundle) {
            auto resource = bundle.resource(QStringLiteral("terrain-metatiles"));
            auto records = resource.value(QStringLiteral("records")).toArray();
            records.replace(block, data);
            resource.insert(QStringLiteral("records"), records);
            bundle.setResource(QStringLiteral("terrain-metatiles"), resource);
        },
        error);
}
bool NutsMilkMetatileModel::setField(const QString& key, const QVariant& value, QString* error) {
    auto data = record();
    if (key == QLatin1String("palette")) {
        int palette = -1;
        for (int i = 0; i < 4; ++i)
            if (value.toString() == tr("BG %1").arg(i)) palette = i;
        if (palette < 0) return false;
        data.insert(QStringLiteral("palette"), palette);
    } else if (key.startsWith(QLatin1String("tile_"))) {
        bool ok = false, validValue = false;
        const int index = key.mid(5).toInt(&ok), tile = value.toInt(&validValue);
        if (!ok || index < 0 || index >= 4 || !validValue || tile < 0 || tile > 255) return false;
        auto tiles = data.value(QStringLiteral("tiles")).toArray();
        tiles.replace(index, tile);
        data.insert(QStringLiteral("tiles"), tiles);
    } else return CompositionModel::setField(key, value, error);
    return write(data, error);
}
QVector<sdk::CompositionPiece> NutsMilkMetatileModel::pieces() const {
    QVector<sdk::CompositionPiece> result;
    for (int i = 0; i < 4; ++i)
        result << sdk::CompositionPiece{QString::number(i), tr(corners[i]), QRect(i % 2 * 8, i / 2 * 8, 8, 8), false};
    return result;
}
void NutsMilkMetatileModel::selectPiece(const QString& id) {
    bool ok = false;
    const int index = id.toInt(&ok);
    if (ok && index >= 0 && index < 4) {
        quadrant_ = index;
        emit selectionChanged();
    }
}
sdk::Library NutsMilkMetatileModel::sheet() const {
    sdk::Library library;
    library.hint = tr("Drag a background CHR tile onto a quadrant");
    library.grid = true;
    library.columns = 8;
    library.cell = QSize(8, 8);
    const int palette = record().value(QStringLiteral("palette")).toInt(-1);
    for (int i = 0; i < 256; ++i) {
        sdk::LibraryItem item;
        item.id = QStringLiteral("chr:%1").arg(i);
        item.label = nes::hex(i);
        item.icon = pattern(i, palette);
        library.items << item;
    }
    return library;
}
void NutsMilkMetatileModel::setCurrentLibraryItem(const QString& id) {
    bool ok = false;
    const int tile = id.mid(4).toInt(&ok);
    if (id.startsWith(QLatin1String("chr:")) && ok && tile >= 0 && tile <= 255) {
        tile_ = tile;
        emit selectionChanged();
    }
}
bool NutsMilkMetatileModel::dropItem(const QString& item, const QString& piece, QString* error) {
    bool valid = false, tileValid = false;
    const int quadrant = piece.toInt(&valid), tile = item.mid(4).toInt(&tileValid);
    if (!valid || quadrant < 0 || quadrant > 3 || !tileValid || tile < 0 || tile > 255 ||
        !item.startsWith(QLatin1String("chr:")))
        return false;
    setCurrentLibraryItem(item);
    return setField(QStringLiteral("tile_%1").arg(quadrant), tile, error);
}
}  // namespace rl::nuts_milk
