#include "gui_recipe.hpp"

#include <QCoreApplication>
#include <QJsonDocument>
#include <iostream>

namespace {
void require(bool condition) {
    if (!condition) throw std::runtime_error("GUI recipe regression failed");
}
}  // namespace

int main(int argc, char** argv) {
    QCoreApplication application(argc, argv);
    try {
        const auto state = QJsonDocument::fromJson(R"({"cells":[["ABC","01 02 03"]]})").object();
        const auto edit = QJsonDocument::fromJson(R"({
            "operation":"table-cell","row":0,"column":0,
            "new_transform":{"kind":"text-codepoint-delta","index":1,"delta":1},
            "state_changes":[{"path":["cells","0","1"],
                "new_transform":{"kind":"hex-byte-delta","index":0,"delta":2}}]
        })")
                              .object();
        const auto resolved = rl::gui_recipe::resolve(edit, state);
        require(resolved.value(QStringLiteral("old")) == QLatin1String("ABC"));
        require(resolved.value(QStringLiteral("new")) == QLatin1String("ACC"));
        require(
            resolved.value(QStringLiteral("state_changes")).toArray().first().toObject().value(QStringLiteral("new")) ==
            QLatin1String("03 02 03"));
        require(!edit.contains(QStringLiteral("old")) && !edit.contains(QStringLiteral("new")));
        require(rl::gui_recipe::resolve(resolved, state) == resolved);
        const auto map = QJsonDocument::fromJson(R"({"cells":[[2,1]]})").object();
        const auto paint = QJsonDocument::fromJson(R"({"operation":"map-toolbar-cell","x":0,"y":0,"new":3})").object();
        require(rl::gui_recipe::resolve(paint, map).value(QStringLiteral("old")).toInt(-1) == 2);
        bool rejected = false;
        try {
            rl::gui_recipe::at(state, {QStringLiteral("cells"), QStringLiteral("-1")});
        } catch (const std::runtime_error&) {
            rejected = true;
        }
        require(rejected);
        rejected = false;
        try {
            rl::gui_recipe::transform(QStringLiteral("ABC"),
                                      {{QStringLiteral("kind"), QStringLiteral("text-codepoint-delta")},
                                       {QStringLiteral("index"), 4},
                                       {QStringLiteral("delta"), 1}});
        } catch (const std::runtime_error&) {
            rejected = true;
        }
        require(rejected);
        std::cout << "GUI recipe transformations and private input resolution passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
