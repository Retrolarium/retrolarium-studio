#include "nuts_milk/plugin/nuts_milk_palette_model.hpp"

#include "nuts_milk/plugin/nuts_milk_session.hpp"

namespace rl::nuts_milk {

NutsMilkPaletteModel::NutsMilkPaletteModel(NutsMilkSession* session, QString resource, QString title)
    : PaletteTableModel(session, resource, std::move(title)), resource_(std::move(resource)) {}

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

bool NutsMilkPaletteModel::assignGamut(int index, QString* error) {
    return PaletteTableModel::assignGamut(index, error);
}

}  // namespace rl::nuts_milk
