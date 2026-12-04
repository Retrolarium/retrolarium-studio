#include "nuts_milk/plugin/nuts_milk_plugin.hpp"
#include "nuts_milk/plugin/nuts_milk_session.hpp"
#include "sdk/plugin.hpp"

namespace rl::nuts_milk {
namespace {
class NutsMilkPlugin final : public sdk::Plugin {
public:
    QString id() const override { return QStringLiteral("nuts-milk"); }
    QString displayName() const override { return QStringLiteral("Nuts & Milk"); }
    bool canOpen(const sdk::ProjectFile& project) const override {
        return project.string(QStringLiteral("project.profile")) == QLatin1String("nuts-milk-jp.v1") &&
               project.string(QStringLiteral("project.source_mode")) == QLatin1String("source");
    }
    std::unique_ptr<sdk::Session> open(const sdk::ProjectFile& project, QString* error) override {
        return NutsMilkSession::open(project, error);
    }
};
}  // namespace
void registerPlugin(sdk::PluginRegistry& registry) { registry.add(std::make_unique<NutsMilkPlugin>()); }
}  // namespace rl::nuts_milk
