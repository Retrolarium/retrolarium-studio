// A ROM opened as it is (profile rom.v1) on synthetic images: the views a NES
// and a Mega Drive ROM get, a byte typed in the hex editor and undone, a
// selection filled, nothing written past the end, a tile
// read and painted back in the cartridge's own bit layout, another layout
// keeping the place, the header, the Mega Drive checksum fixed, and Save
// writing the working copy only. Every tile layout round-trips, and pictures
// among random bytes are found, their edges and layout too, even where they
// start between tiles. Needs no project.
//   rom_project_test

#include "rom/rom_models.hpp"
#include "rom/rom_session.hpp"
#include "rom/tile_formats.hpp"
#include "sdk/project_file.hpp"

#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDir>
#include <QFile>
#include <QTemporaryDir>
#include <QUndoStack>

#include <iostream>
#include <stdexcept>

using namespace rl;

namespace {

void expect(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

void writeFile(const QString& path, const QByteArray& bytes) {
    QFile file(path);
    expect(file.open(QIODevice::WriteOnly) && file.write(bytes) == bytes.size(), "a file is written");
}

std::unique_ptr<rom::RomSession> project(const QTemporaryDir& directory, const QString& platform,
                                         const QByteArray& image) {
    QDir(directory.path()).mkpath(QStringLiteral("original"));
    writeFile(directory.filePath(QStringLiteral("game.bin")), image);
    writeFile(directory.filePath(QStringLiteral("original/game.bin")), image);
    const QString text =
        QStringLiteral(
            "schema = \"retrolarium.project\"\nschema_version = 1\n\n[project]\nid = \"game\"\n"
            "name = \"Game\"\nplatform = \"%1\"\nprofile = \"rom.v1\"\nsource_mode = \"rom\"\n\n"
            "[source]\nrom = \"game.bin\"\noriginal = \"original/game.bin\"\nsha256 = \"%2\"\n")
            .arg(platform, QString::fromLatin1(QCryptographicHash::hash(image, QCryptographicHash::Sha256).toHex()));
    const QString path = directory.filePath(QStringLiteral("game.rlj"));
    writeFile(path, text.toUtf8());
    QString error;
    const sdk::ProjectFile file = sdk::ProjectFile::load(path, &error);
    expect(file.isValid(), "the project file reads");
    auto session = rom::RomSession::open(file, &error);
    expect(session != nullptr, "the ROM project opens");
    return session;
}

// Random bytes, then 128 tiles of a picture in `id`, then random bytes.
QByteArray picturesAmidNoise(const QString& id) {
    const rom::tiles::Format& format = rom::tiles::format(id);
    quint32 seed = 12345;
    auto noise = [&seed](int length) {
        QByteArray bytes(length, '\0');
        for (char& byte : bytes) {
            seed = seed * 1103515245u + 12345u;
            byte = char((seed >> 16) & 0xff);
        }
        return bytes;
    };
    QByteArray bytes = noise(8192);
    const int colors = 1 << format.bits;
    for (int tile = 0; tile < 128; ++tile) {
        rom::tiles::Pixels pixels{};
        for (int i = 0; i < 64; ++i) pixels[i] = quint8(((i % 8 + 1) / 3 + (i / 16) * 5 + tile * 7) % colors);
        QByteArray packed(format.bytes, '\0');
        rom::tiles::encode(format, pixels, packed.data());
        bytes += packed;
    }
    return bytes + noise(8192);
}

void tileFormats() {
    for (const rom::tiles::Format& format : rom::tiles::formats()) {
        rom::tiles::Pixels pixels{};
        for (int i = 0; i < 64; ++i) pixels[i] = quint8((i * 7 + i / 8) % (1 << format.bits));
        QByteArray packed(format.bytes, char(0x55));
        rom::tiles::encode(format, pixels, packed.data());
        if (format.layout == rom::tiles::Layout::Mode7) {
            for (int i = 0; i < 128; i += 2) expect(packed.at(i) == char(0x55), "Mode 7 keeps tile map bytes");
        }
        expect(rom::tiles::decode(format, packed.constData()) == pixels, "a layout round-trips");
    }
    for (const char* id : {"nes", "snes4", "md", "8bpp"}) {
        const QByteArray bytes = picturesAmidNoise(QLatin1String(id));
        expect(rom::tiles::detect(bytes, 0) == QLatin1String(id), "the layout of pictures among noise guessed");
        const rom::tiles::Format& format = rom::tiles::format(QLatin1String(id));
        const QVector<rom::tiles::Section> found = rom::tiles::sections(bytes, 0, format);
        expect(found.size() == 1 && found.at(0).offset == 8192 && found.at(0).tiles == 128,
               "the pictures found as one section");
    }
    expect(rom::tiles::detect(QByteArray(4096, '\0'), 0).isEmpty(), "nothing guessed for empty bytes");

    const QVector<rom::tiles::Group> nes = rom::tiles::groups(picturesAmidNoise(QStringLiteral("nes")), 0);
    expect(nes.size() == 1 && nes.at(0).offset == 8192 && nes.at(0).tiles == 128 &&
               nes.at(0).format == QLatin1String("nes"),
           "a group of tiles: its edges and its layout");
    const QByteArray shifted = QByteArray(6, char(0x5a)) + picturesAmidNoise(QStringLiteral("md"));
    const QVector<rom::tiles::Group> md = rom::tiles::groups(shifted, 0, {QStringLiteral("md")});
    expect(md.size() == 1 && md.at(0).offset == 8198 && md.at(0).tiles == 128, "a group that starts between tiles");
}

QStringList kindIds(const rom::RomSession& session) {
    QStringList ids;
    for (const sdk::Kind& kind : session.kinds()) ids << kind.id;
    return ids;
}

}  // namespace

int main(int argc, char** argv) {
    QCoreApplication app(argc, argv);
    try {
        // A NES image: iNES header, 16 KB PRG, 8 KB CHR.
        QByteArray nes(16 + 16384 + 8192, '\0');
        nes.replace(0, 4, QByteArray("NES\x1a", 4));
        nes[4] = 1;
        nes[5] = 1;
        nes[6] = 0x01;  // vertical mirroring, mapper 0
        const int chr = 16 + 16384;
        // Tile 0: row 0 all pen 1, row 1 all pen 2, row 2 pen 3 at the left.
        nes[chr + 0] = char(0xff);
        nes[chr + 9] = char(0xff);
        nes[chr + 2] = char(0x80);
        nes[chr + 10] = char(0x80);

        QTemporaryDir nesDir;
        auto session = project(nesDir, QStringLiteral("nes"), nes);
        expect(kindIds(*session) == QStringList({"hex", "tiles", "header", "playtest"}), "a NES ROM's views");
        expect(session->graphicsArea() == qMakePair(chr, 8192), "the CHR ROM holds the tiles");

        {
            QTemporaryDir damaged;
            auto safe = project(damaged, QStringLiteral("nes"), nes);
            writeFile(damaged.filePath(QStringLiteral("original/game.bin")), nes.left(32));
            QString reason;
            const auto descriptor = sdk::ProjectFile::load(damaged.filePath(QStringLiteral("game.rlj")), &reason);
            expect(rom::RomSession::open(descriptor, &reason) == nullptr,
                   "a truncated original cannot replace the working ROM");
            expect(safe->rom() == nes, "the current session retains its intact working copy");
        }
        for (const int mapper : {0, 3, 66}) {
            QTemporaryDir bankDir;
            QByteArray banked(16 + 32768 + 8192, 0);
            banked.replace(0, 4, QByteArray("NES\x1a", 4));
            banked[4] = 2;
            banked[5] = 1;
            banked[6] = char((mapper & 15) << 4);
            banked[7] = char(mapper & 0xf0);
            auto bankSession = project(bankDir, QStringLiteral("nes"), banked);
            rom::HexModel bankHex(bankSession.get());
            bankHex.setCursor(16 + 0x4000);
            bool upper = false;
            for (const auto& field : bankHex.inspect().fields) {
                if (field.key == QLatin1String("place"))
                    upper = field.value.toString().endsWith(QStringLiteral("$C000"));
            }
            expect(upper, "32K PRG upper half");
        }
        {
            QTemporaryDir taggedDir;
            QByteArray tagged(16 + 32768 + 8192 + 1, 0);
            tagged.replace(0, 4, QByteArray("NES\x1a", 4));
            tagged[4] = 2;
            tagged[5] = 1;
            tagged.replace(7, 9, "DiskDude!");
            auto dump = project(taggedDir, QStringLiteral("nes"), tagged);
            rom::HexModel model(dump.get());
            const auto location = [&](int offset) {
                model.setCursor(offset);
                for (const auto& field : model.inspect().fields)
                    if (field.key == QLatin1String("place")) return field.value.toString();
                return QString();
            };
            expect(location(16 + 0x4000).endsWith(QStringLiteral("$C000")), "old iNES upper bank");
            expect(location(tagged.size() - 2).endsWith(QStringLiteral("$01FFF")), "last CHR byte");
            expect(location(tagged.size() - 1).isEmpty(), "trailing data is neither CHR nor PRG");
        }
        rom::HexModel hex(session.get());
        expect(hex.size() == nes.size() && hex.bytes(0, 4) == QByteArray("NES\x1a", 4), "the bytes");
        QString error;
        expect(!hex.writeBytes(nes.size() - 1, QByteArray(2, char(1)), QStringLiteral("Past"), &error),
               "nothing written past the end");
        expect(hex.writeBytes(16, QByteArray(1, char(0xa5)), QStringLiteral("Type"), &error), "a byte typed");
        expect(quint8(session->rom().at(16)) == 0xa5 && hex.isByteDirty(16) && !hex.isByteDirty(15),
               "the byte changed");
        session->undoStack()->undo();
        expect(session->rom().at(16) == 0 && !hex.isByteDirty(16), "undone");
        // Bytes typed one after another are one step, holding those bytes only.
        const int steps = session->undoStack()->index();
        for (int i = 0; i < 3; ++i) {
            hex.writeBytes(16 + i, QByteArray(1, char(0x11 * (i + 1))), QStringLiteral("Type"), &error);
        }
        hex.writeBytes(18, QByteArray(1, char(0x3f)), QStringLiteral("Type"), &error);
        expect(session->undoStack()->index() == steps + 1 && session->rom().mid(16, 3) == QByteArray("\x11\x22\x3f"),
               "typing is one undo step");
        hex.writeBytes(19, QByteArray(1, char(0x77)), QStringLiteral("Fill"), &error, false);
        expect(session->undoStack()->index() == steps + 2, "one-byte fill starts its own step");
        session->undoStack()->undo();
        session->undoStack()->undo();
        expect(session->rom().mid(16, 3) == QByteArray(3, '\0'), "undone as one");
        // Saved, the project has nothing to save, though it differs from the original.
        hex.writeBytes(16, QByteArray(1, char(0x5a)), QStringLiteral("Type"), &error);
        expect(session->isModified() && session->save(&error) && !session->isModified() && hex.isByteDirty(16),
               "saved: not modified, the byte still marked against the original");
        session->undoStack()->undo();
        expect(session->isModified() && session->rom().at(16) == 0, "undone past the save: modified again");
        expect(hex.setField(QStringLiteral("goto"), QStringLiteral("$4010"), &error) && hex.cursor() == 0x4010,
               "go to an offset");
        hex.setSelection(0x2f, 0x20);
        expect(hex.hasSelection() && hex.selectionFirst() == 0x20 && hex.selectionLast() == 0x2f, "a selection");
        expect(hex.writeBytes(0x20, QByteArray(16, char(0xff)), QStringLiteral("Fill"), &error) &&
                   session->rom().mid(0x20, 16) == QByteArray(16, char(0xff)),
               "the selection filled");
        session->undoStack()->undo();
        expect(session->rom().mid(0x20, 16) == nes.mid(0x20, 16), "and the fill undone");

        rom::RomTileModel whole(session.get());
        expect(whole.penCount() == 4 && whole.tileCount() == (16384 + 8192) / 16, "every NES tile of the file");
        const QVector<sdk::DocumentGroup> tileDocuments = session->documents(QStringLiteral("tiles"));
        expect(tileDocuments.size() == 1 && tileDocuments.at(0).documents.size() == 2 &&
                   tileDocuments.at(0).documents.at(1).id == QLatin1String("group-0"),
               "the whole ROM, then the CHR ROM");
        rom::RomTileModel tiles(session.get(), QStringLiteral("group-0"));
        expect(tiles.tileCount() == 512, "the CHR ROM's tiles");
        const QVector<quint8> pixels = tiles.tilePixels(0);
        expect(pixels[0] == 1 && pixels[7] == 1 && pixels[8] == 2 && pixels[16] == 3 && pixels[17] == 0,
               "planes decoded");
        tiles.beginStroke();
        expect(tiles.setPixel(QPoint(7, 2), 3), "a pixel painted");
        tiles.endStroke();
        expect(quint8(session->rom().at(chr + 2)) == 0x81 && quint8(session->rom().at(chr + 10)) == 0x81,
               "painted into both planes");
        expect(tiles.isTileDirty(0) && !tiles.isTileDirty(1), "the tile changed");
        tiles.setCurrentTile(5);
        tiles.setFormat(QStringLiteral("md"));
        expect(tiles.penCount() == 16 && tiles.currentTile() == 2, "another layout keeps the place");
        tiles.setFormat(QStringLiteral("nes"));
        const rom::tiles::Pixels moved =
            rom::tiles::decode(rom::tiles::format(QStringLiteral("nes")), session->rom().constData() + chr + 1);
        expect(tiles.canShiftStart() && tiles.shiftStart(1) &&
                   tiles.tilePixels(0) == QVector<quint8>(moved.begin(), moved.end()),
               "the start moved a byte");
        expect(tiles.shiftStart(-1) && tiles.tilePixels(0)[0] == 1, "and back");

        rom::HeaderModel header(session.get());
        bool mapper = false;
        for (int row = 0; row < header.rowCount(); ++row) {
            if (header.cell(row, 0) == QLatin1String("Mapper")) mapper = header.cell(row, 1) == QLatin1String("0");
        }
        expect(mapper, "the mapper read");
        QByteArray oldNes = nes;
        oldNes.replace(7, 9, "DiskDude!");
        QTemporaryDir oldDir;
        auto oldDump = project(oldDir, QStringLiteral("nes"), oldNes);
        expect(rom::HeaderModel(oldDump.get()).cell(6, 1) == QStringLiteral("0"), "ignore old dumper tags");
        oldNes[7] = char(0x48);
        oldNes[8] = char(0x01);
        QTemporaryDir modernDir;
        auto modern = project(modernDir, QStringLiteral("nes"), oldNes);
        expect(rom::HeaderModel(modern.get()).cell(6, 1) == QStringLiteral("320"), "keep NES 2.0 mapper bits");

        expect(session->save(&error), "saved");
        QFile working(nesDir.filePath(QStringLiteral("game.bin")));
        QFile original(nesDir.filePath(QStringLiteral("original/game.bin")));
        expect(working.open(QIODevice::ReadOnly) && original.open(QIODevice::ReadOnly), "both files open");
        expect(working.readAll() == session->rom() && original.readAll() == nes,
               "the working copy saved, the original kept");

        // A saved CHR edit and a separate PRG edit. Revert on the CHR group
        // changes only that bank, including after saving and reopening.
        working.close();
        original.close();
        expect(hex.writeBytes(16, QByteArray(1, char(0x5a)), QStringLiteral("Type"), &error), "PRG changed");
        const QByteArray edited = session->rom();
        QByteArray expected = nes;
        expected[16] = char(0x5a);
        const QString tileKind = QStringLiteral("tiles"), bank = QStringLiteral("group-0");
        expect(session->revert(tileKind, bank, &error) && session->rom() == expected, "only CHR restored");
        expect(!session->canRevert(tileKind, bank) && session->canRevert(tileKind, QStringLiteral("all")),
               "revert availability follows the selected range");
        session->undoStack()->undo();
        expect(session->rom() == edited, "undo restores the saved CHR edit");
        session->undoStack()->redo();
        expect(session->rom() == expected && session->save(&error), "the scoped revert saved");
        auto reopened =
            rom::RomSession::open(sdk::ProjectFile::load(nesDir.filePath(QStringLiteral("game.rlj")), &error), &error);
        expect(reopened && reopened->rom() == expected, "the PRG edit survives reopening");

        // A Mega Drive image with a wrong checksum.
        QByteArray md(0x400, '\0');
        md.replace(0x100, 16, QByteArray("SEGA MEGA DRIVE "));
        md[0x200] = 0x12;
        md[0x201] = 0x34;
        md[0x3fe] = 0x00;
        md[0x3ff] = 0x01;
        QTemporaryDir mdDir;
        auto drive = project(mdDir, QStringLiteral("megadrive"), md);
        rom::HeaderModel mdHeader(drive.get());
        expect(mdHeader.actions().size() == 1, "a wrong checksum can be fixed");
        mdHeader.triggerAction(QStringLiteral("fix-checksum"));
        expect(quint8(drive->rom().at(0x18e)) == 0x12 && quint8(drive->rom().at(0x18f)) == 0x35,
               "the checksum written");
        expect(mdHeader.actions().isEmpty(), "and then right");
        QByteArray padded(0x208, '\0');
        padded.replace(0x100, 4, "SEGA");
        padded.replace(0x200, 8, QByteArray::fromHex("0001000200030004"));
        padded.replace(0x1a0, 8, QByteArray::fromHex("0010000000100203"));
        padded[0x18f] = 3;
        QTemporaryDir paddedDir;
        auto shortRom = project(paddedDir, QStringLiteral("megadrive"), padded);
        expect(rom::HeaderModel(shortRom.get()).actions().isEmpty(), "ignore padding after the declared ROM");
        padded[0x1a7] = 2;
        padded[0x202] = 2;
        padded[0x203] = char(0xff);
        QTemporaryDir oddDir;
        auto odd = project(oddDir, QStringLiteral("megadrive"), padded);
        rom::HeaderModel(odd.get()).triggerAction(QStringLiteral("fix-checksum"));
        expect(odd->rom().mid(0x18e, 2) == QByteArray::fromHex("0201"), "zero-pad a partial final word");

        rom::RomTileModel mdTiles(drive.get());
        expect(mdTiles.penCount() == 16 && mdTiles.tilePixels(16)[0] == 1 && mdTiles.tilePixels(16)[1] == 2,
               "Mega Drive nibbles");

        QTemporaryDir extendedDir;
        QByteArray extended(16 + 256 * 16384 + 8192, 0);
        extended.replace(0, 4, QByteArray("NES\x1a", 4));
        extended[5] = 1;
        extended[7] = 8;
        extended[9] = 1;
        auto large = project(extendedDir, QStringLiteral("nes"), extended);
        rom::HeaderModel extendedHeader(large.get());
        expect(extendedHeader.cell(4, 1) == QStringLiteral("4096 KB"), "header shows high PRG count");
        expect(large->tileRange(bank).offset == 16 + 256 * 16384, "NES 2.0 uses the high PRG count");
        large->write(9, QByteArray(1, char(15)), QStringLiteral("Exponent"));
        expect(large->tileRange(bank).length == 0, "unsupported layout has no guessed bank");
        large->undoStack()->undo();
        expect(large->tileRange(bank).offset == 16 + 256 * 16384, "undo restores the bank");
        large->undoStack()->redo();
        expect(large->tileRange(bank).length == 0, "redo drops the bank");

        QTemporaryDir otherDir;
        auto other = project(otherDir, QStringLiteral("unknown"), QByteArray(64, '\x55'));
        expect(kindIds(*other) == QStringList({"hex", "tiles", "header"}), "an unknown system: no playtest");
        rom::RomTileModel otherTiles(other.get());
        expect(otherTiles.formatId() == QLatin1String("md") && otherTiles.penCount() == 16,
               "no layout guessed: 4 bits a pixel");
        tileFormats();
    } catch (const std::exception& problem) {
        std::cerr << "FAIL: " << problem.what() << "\n";
        return 1;
    }
    std::cout << "rom_project_test: ok\n";
    return 0;
}
