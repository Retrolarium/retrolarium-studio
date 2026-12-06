#pragma once

#include "nes/editors.hpp"

namespace rl::nuts_milk {

class NutsMilkSession;

class NutsMilkPaletteModel final : public nes::PaletteTableModel {
    Q_OBJECT
public:
    NutsMilkPaletteModel(NutsMilkSession* session, QString resource, QString title);
    sdk::Inspection inspect() const override;
    bool assignGamut(int index, QString* error) override;
    QVector<sdk::PaletteSample> samples() const override;

private:
    NutsMilkSession* session_;
    QString resource_;
};

}  // namespace rl::nuts_milk
