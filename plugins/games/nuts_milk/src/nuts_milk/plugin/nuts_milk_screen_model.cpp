#include "nuts_milk/plugin/nuts_milk_screen_model.hpp"
#include "nes/bundle.hpp"
#include "nes/editors.hpp"
#include "nuts_milk/plugin/nuts_milk_session.hpp"
#include <QJsonArray>
#include <QJsonObject>
#include <QPainter>
#include <algorithm>
namespace rl::nuts_milk {
namespace {
constexpr int W = 32, H = 30, N = W * H;
QVector<int> titlePalette(const nes::Bundle& bundle, const QJsonObject& native) {
    QVector<int> values = bundle.tableValues(QStringLiteral("main-palettes"));
    for (const auto& value : native.value(QStringLiteral("title_colors")).toArray()) {
        const auto color = value.toObject();
        const int index = color.value(QStringLiteral("index")).toInt(-1);
        if (index >= 0 && index < values.size()) values[index] = color.value(QStringLiteral("value")).toInt();
    }
    return values;
}
QJsonArray commands(const nes::Bundle& b) {
    return b.resource(QStringLiteral("title-screen")).value(QStringLiteral("commands")).toArray();
}
}  // namespace
NutsMilkScreenModel::NutsMilkScreenModel(NutsMilkSession* s) : TileMapModel(s), session_(s) {
    connect(s, &sdk::Session::contentChanged, this, &sdk::EditorModel::contentChanged);
}
QVector<int> NutsMilkScreenModel::attributes() const {
    return nes::intsOf(session_->nativePreview().value(QStringLiteral("title_attributes")));
}
QVector<int> NutsMilkScreenModel::cells() const {
    QVector<int> out(N, session_->nativePreview().value(QStringLiteral("blank_tile")).toInt());
    for (const auto& v : commands(session_->bundle())) {
        auto c = v.toObject();
        int address = c.value(QStringLiteral("address")).toInt();
        auto bytes = c.value(QStringLiteral("values")).toArray();
        for (int i = 0; i < bytes.size(); ++i) {
            int at = address - 0x2000 + i;
            if (at >= 0 && at < N) out[at] = bytes.at(i).toInt();
        }
    }
    return out;
}
int NutsMilkScreenModel::cellValue(QPoint p) const {
    if (p.x() < 0 || p.y() < 0 || p.x() >= W || p.y() >= H) return -1;
    return cells().value(p.y() * W + p.x(), -1);
}
bool NutsMilkScreenModel::isCellEditable(QPoint p) const {
    if (p.x() < 0 || p.y() < 0 || p.x() >= W || p.y() >= H) return false;
    int address = 0x2000 + p.y() * W + p.x();
    for (const auto& v : commands(session_->bundle())) {
        auto c = v.toObject();
        int start = c.value(QStringLiteral("address")).toInt(), n = c.value(QStringLiteral("values")).toArray().size();
        if (address >= start && address < start + n) return true;
    }
    return false;
}
QString NutsMilkScreenModel::lockReason(QPoint) const {
    return tr("Only cells written by the title screen's fixed PPU list are editable.");
}
sdk::Budget NutsMilkScreenModel::budget() const { return {tr("Fixed PPU display list · 369 / 369 bytes"), 369, 369}; }
sdk::Inspection NutsMilkScreenModel::inspect() const {
    sdk::Inspection i;
    i.kicker = tr("NUTS & MILK · JAPAN");
    i.title = title();
    i.note =
        tr("This is the statically loaded title/menu list. The engine clears the "
           "nametable to tile $20, initializes the attribute table, loads these "
           "18 packets, and uses background CHR at PPU $1000. Only list-covered "
           "cells can be edited; packet addresses and lengths are fixed.");
    sdk::Field f;
    f.key = QStringLiteral("packets");
    f.label = tr("PPU packets");
    f.type = sdk::Field::Type::ReadOnly;
    f.value = 18;
    i.fields << f;
    i.engineTag = QStringLiteral("nuts-milk.ppu-display-list.v1");
    i.engine << sdk::EngineRow{tr("CPU source"), QStringLiteral("$EDDC–$EF4C")};
    i.engine << sdk::EngineRow{tr("PPU range"), QStringLiteral("$2000–$23BF")};
    i.engine << sdk::EngineRow{tr("Palette"), QStringLiteral("main table + title overrides $3F06/$3F07/$3F0D")};
    i.engine << sdk::EngineRow{tr("Pattern table"), QStringLiteral("Background $1000")};
    return i;
}
QVector<sdk::Tool> NutsMilkScreenModel::tools() const {
    return {{QStringLiteral("select"), tr("Select a cell"), QStringLiteral("select")},
            {QStringLiteral("place"), tr("Place a CHR pattern"), QStringLiteral("place")}};
}
sdk::Library NutsMilkScreenModel::sheet() const {
    sdk::Library l;
    l.hint = tr("Choose a CHR pattern and place it on a writable title screen cell");
    l.grid = true;
    l.columns = 16;
    l.cell = QSize(8, 8);
    for (int t = 1; t < 256; ++t) {
        sdk::LibraryItem item;
        item.id = QStringLiteral("tile:%1").arg(t);
        item.label = nes::hex(t);
        item.icon = QImage(8, 8, QImage::Format_ARGB32_Premultiplied);
        auto pens = session_->bundle().tilePixels(QStringLiteral("graphics"), t + 256);
        auto p = titlePalette(session_->bundle(), session_->nativePreview());
        for (int y = 0; y < 8; ++y)
            for (int x = 0; x < 8; ++x) item.icon.setPixelColor(x, y, nes::color(p.value(pens.value(y * 8 + x), 0x0f)));
        l.items << item;
    }
    return l;
}
QString NutsMilkScreenModel::currentLibraryItem() const { return QStringLiteral("tile:%1").arg(selectedTile_); }
void NutsMilkScreenModel::setCurrentLibraryItem(const QString& id) {
    if (!id.startsWith(QLatin1String("tile:"))) return;
    bool ok = false;
    int v = id.mid(5).toInt(&ok);
    if (ok && v > 0 && v < 256 && v != selectedTile_) {
        selectedTile_ = v;
        emit selectionChanged();
    }
}
QImage NutsMilkScreenModel::render() const {
    QImage image(W * 8, H * 8, QImage::Format_ARGB32_Premultiplied);
    auto tiles = cells();
    auto attrs = attributes();
    auto palette = titlePalette(session_->bundle(), session_->nativePreview());
    for (int ty = 0; ty < H; ++ty)
        for (int tx = 0; tx < W; ++tx) {
            int tile = tiles[ty * W + tx];
            int a = attrs[(ty / 4) * 8 + tx / 4];
            int shift = (((ty % 4) / 2) * 2 + ((tx % 4) / 2)) * 2;
            int pi = (a >> shift) & 3;
            auto pens = session_->bundle().tilePixels(QStringLiteral("graphics"), tile + 256);
            for (int py = 0; py < 8; ++py)
                for (int px = 0; px < 8; ++px) {
                    int pen = pens.value(py * 8 + px);
                    image.setPixelColor(tx * 8 + px, ty * 8 + py, nes::color(palette.value(pi * 4 + pen, 0x0f)));
                }
        }
    QPainter p(&image);
    p.setPen(QPen(QColor(80, 180, 255, 170), 1));
    for (int y = 0; y < H; ++y)
        for (int x = 0; x < W; ++x)
            if (isCellEditable({x, y})) p.drawRect(x * 8, y * 8, 7, 7);
    return image;
}
bool NutsMilkScreenModel::commitCell(int index, int tile, QString* error) {
    return session_->editBundle(
        tr("Edit title screen tile"),
        [index, tile](nes::Bundle& b) {
            auto r = b.resource(QStringLiteral("title-screen"));
            auto list = r.value(QStringLiteral("commands")).toArray();
            int address = 0x2000 + index;
            for (int i = 0; i < list.size(); ++i) {
                auto c = list.at(i).toObject();
                int start = c.value(QStringLiteral("address")).toInt();
                auto values = c.value(QStringLiteral("values")).toArray();
                if (address < start || address >= start + values.size()) continue;
                values.replace(address - start, tile);
                c.insert(QStringLiteral("values"), values);
                list.replace(i, c);
                r.insert(QStringLiteral("commands"), list);
                b.setResource(QStringLiteral("title-screen"), r);
                return;
            }
            throw nes::BundleError("selected PPU cell is outside the fixed title display list");
        },
        error);
}
bool NutsMilkScreenModel::placeObject(const QString& id, QPoint p, QString* error) {
    setCurrentLibraryItem(id);
    if (!isCellEditable(p)) {
        if (error) *error = lockReason(p);
        return false;
    }
    return commitCell(p.y() * W + p.x(), selectedTile_, error);
}
}  // namespace rl::nuts_milk
