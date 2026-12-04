#include "builtin_plugins.hpp"

#include "alien_soldier/plugin/alien_soldier_plugin.hpp"
#include "castle_excellent/plugin/castle_excellent_plugin.hpp"
#include "doraemon/plugin/doraemon_plugin.hpp"
#include "flicky/plugin/flicky_plugin.hpp"
#include "pacman/plugin/pacman_plugin.hpp"
#include "nuts_milk/plugin/nuts_milk_plugin.hpp"
#include "rom/rom_plugin.hpp"
#include "smb/plugin/smb_plugin.hpp"
#include "solomon/plugin/solomon_plugin.hpp"
#include "sdk/plugin.hpp"

namespace rl::plugins {

// The one place that names concrete plugins. Add a line per plugin.
void registerBuiltinPlugins() {
    sdk::PluginRegistry& registry = sdk::PluginRegistry::instance();
    alien_soldier::registerPlugin(registry);
    castle_excellent::registerPlugin(registry);
    doraemon::registerPlugin(registry);
    flicky::registerPlugin(registry);
    pacman::registerPlugin(registry);
    nuts_milk::registerPlugin(registry);
    rom::registerPlugin(registry);
    smb::registerPlugin(registry);
    solomon::registerPlugin(registry);
}

}  // namespace rl::plugins
