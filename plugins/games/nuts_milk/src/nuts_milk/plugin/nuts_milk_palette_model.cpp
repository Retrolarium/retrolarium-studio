#include "nuts_milk/plugin/nuts_milk_palette_model.hpp"

#include "nuts_milk/plugin/nuts_milk_session.hpp"
#include "nes/palette.hpp"

namespace rl::nuts_milk {

NutsMilkPaletteModel::NutsMilkPaletteModel(NutsMilkSession* session, QString resource, QString title)
    : PaletteTableModel(session, resource, std::move(title)), session_(session), resource_(std::move(resource)) {}

sdk::Inspection NutsMilkPaletteModel::inspect() const {
    sdk::Inspection result = PaletteTableModel::inspect();
    if (resource_ == QLatin1String("main-palettes")) {
        result.note +=
            tr(" This table remains editable. The title screen applies "
               "runtime writes at PPU $3F06, $3F07 and $3F0D, so those "
               "effective title colors can differ from this table.");
    } else {
        result.note +=
            tr(" These eight colors replace PPU $3F08-$3F0F for each "
               "stage palette set.");
    }
    return result;
}

QVector<sdk::PaletteSample> NutsMilkPaletteModel::samples() const {
    // A single picture follows the row; no independent location selector.
    if (resource_ == QLatin1String("main-palettes")) {
        const int row = currentEntry().y();
        const auto colors = session_->bundle().tableValues(resource_);
        const bool sprites = row >= 4;
        QImage image(128, 128, QImage::Format_ARGB32_Premultiplied);
        image.fill(Qt::transparent);
        for (int tile = 0; tile < 256; ++tile) {
            const auto pens = session_->bundle().tilePixels(QStringLiteral("graphics"), tile + (sprites ? 0 : 256));
            for (int y = 0; y < 8; ++y)
                for (int x = 0; x < 8; ++x) {
                    const int pen = pens.value(y * 8 + x);
                    if (sprites && pen == 0) continue;
                    image.setPixelColor(tile % 16 * 8 + x, tile / 16 * 8 + y, nes::color(colors.value(row * 4 + pen)));
                }
        }
        sdk::PaletteSample sample;
        sample.row = row;
        sample.label = rows().at(row).label;
        sample.caption = tr("Shared CHR recolored with the selected palette row · preview only");
        sample.image = image;
        return {sample};
    }
    for (const auto& sample : PaletteTableModel::samples())
        if (sample.row == currentEntry().y()) return {sample};
    return {};
}

bool NutsMilkPaletteModel::assignGamut(int index, QString* error) {
    return PaletteTableModel::assignGamut(index, error);
}

}  // namespace rl::nuts_milk
