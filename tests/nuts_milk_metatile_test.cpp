// Synthetic project data only. Malformed-project cases are reserved for CI.
#include "nuts_milk/plugin/nuts_milk_metatile_model.hpp"
#include "nuts_milk/plugin/nuts_milk_session.hpp"
#include "sdk/project_file.hpp"

#include <QApplication>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QTemporaryDir>
#include <iostream>
#include <stdexcept>

namespace {
void require(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}
QJsonArray repeated(int count, const QJsonValue& value = 0) {
    QJsonArray result;
    for (int i = 0; i < count; ++i) result.append(value);
    return result;
}
void write(const QString& path, const QJsonObject& value) {
    QFile file(path);
    const auto bytes = QJsonDocument(value).toJson();
    require(file.open(QIODevice::WriteOnly) && file.write(bytes) == bytes.size(), "write synthetic fixture");
}
}  // namespace

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    try {
        QTemporaryDir directory;
        require(directory.isValid(), "temporary project");
        QDir root(directory.path());
        require(root.mkpath(QStringLiteral("content")) && root.mkpath(QStringLiteral("generated/assets")),
                "project directories");
        const QJsonObject descriptor{{"tiles", repeated(4)}, {"palette", 0}};
        write(root.filePath(QStringLiteral("generated/assets/native-preview.json")),
              {{"schema", "retrolarium.nuts-milk-native-preview"},
               {"schema_version", 4},
               {"terrain", repeated(4, descriptor)},
               {"sprites", repeated(5, descriptor)},
               {"title_attributes", repeated(64)},
               {"title_colors", repeated(3)},
               {"motion_tile_phases", repeated(3)},
               {"water_tiles", repeated(2)},
               {"audio", QJsonObject{{"tracks", repeated(3, QJsonObject{})}}}});
        QJsonArray resources;
        const auto add = [&resources](const char* id, const char* key, const QJsonArray& values) {
            resources.append(QJsonObject{{"id", id}, {key, values}});
        };
        add("graphics", "tiles", repeated(512, repeated(8, repeated(8, 1))));
        add("terrain-metatiles", "records", repeated(4, descriptor));
        add("levels", "stages", repeated(50, QJsonObject{}));
        add("title-screen", "cells", {});
        add("stage-timers", "records", repeated(6, QJsonObject{}));
        add("actor-configurations", "records", repeated(2, QJsonObject{{"direction", 0}, {"start_x", 1}}));
        add("stage-bonus-steps", "records", repeated(50, QJsonObject{}));
        add("actor-motion", "deltas", repeated(48));
        add("music", "tracks", repeated(3, QJsonObject{}));
        add("main-palettes", "values", repeated(32, 1));
        add("stage-palettes", "values", repeated(32, 1));
        write(root.filePath(QStringLiteral("content/graphics.json")), {{"resources", resources}});
        QString error;
        const auto project = rl::sdk::ProjectFile::parse(
            QStringLiteral("schema = 'retrolarium.project'\n[[workspace.tabs]]\n"
                           "codec = 'nes.chr-2bpp.v1'\ndocument = 'content/graphics.json'\n"),
            root.filePath(QStringLiteral("fixture.rlj")), &error);
        require(project.isValid(), "synthetic project parses");
        auto session = rl::nuts_milk::NutsMilkSession::open(project, &error);
        require(bool(session), qPrintable(error));
        rl::nuts_milk::NutsMilkMetatileModel model(session.get(), 0);
        const QRgb fallback = 0xff606060U;
        for (const int palette : {0, 3, -1, 4, 99}) {
            require(session->editBundle(
                        QStringLiteral("Synthetic palette case"),
                        [palette](rl::nes::Bundle& bundle) {
                            auto resource = bundle.resource(QStringLiteral("terrain-metatiles"));
                            auto records = resource.value(QStringLiteral("records")).toArray();
                            auto record = records.at(0).toObject();
                            record.insert(QStringLiteral("palette"), palette);
                            records.replace(0, record);
                            resource.insert(QStringLiteral("records"), records);
                            bundle.setResource(QStringLiteral("terrain-metatiles"), resource);
                        },
                        &error),
                    "set synthetic record");
            const auto image = model.render();
            require(image.size() == QSize(16, 16), "metatile preview dimensions");
            const bool valid = palette >= 0 && palette <= 3;
            require((image.pixel(0, 0) != fallback) == valid, "valid artwork or neutral fallback");
            const auto sheet = model.sheet();
            require(sheet.items.size() == 256, "CHR library retains every tile");
            require((sheet.items.first().icon.pixel(0, 0) != fallback) == valid, "library uses the same bounds");
        }
        std::cout << "Synthetic metatile preview bounds passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
