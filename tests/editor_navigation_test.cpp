// Synthetic editor state only; no ROMs or external processes.
#include "editors/hex_editor.hpp"
#include "sdk/editor_model.hpp"

#include <QApplication>
#include <QScrollBar>
#include <QUndoStack>
#include <iostream>
#include <stdexcept>

namespace {
void require(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}
class Map final : public rl::sdk::TileMapModel {
public:
    explicit Map(QUndoStack* stack) { clearSelectionOnHistoryChange(stack); }
    QString title() const override { return {}; }
    rl::sdk::Inspection inspect() const override { return {}; }
    QSize gridSize() const override { return {1, 1}; }
    QSize cellSize() const override { return {8, 8}; }
    QVector<rl::sdk::Tool> tools() const override { return {}; }
    QImage render() const override { return {}; }
    QString selectedObject() const override { return selected; }
    void selectObject(const QString& id) override { selected = id; }
    QString selected;
};
class Bytes final : public rl::sdk::HexModel {
public:
    QString title() const override { return {}; }
    rl::sdk::Inspection inspect() const override { return {}; }
    int size() const override { return 64; }
    QByteArray bytes(int, int length) const override { return QByteArray(length, 0); }
    bool writeBytes(int, const QByteArray&, const QString&, QString*, bool) override { return false; }
};
}  // namespace
int main(int argc, char** argv) {
    QApplication app(argc, argv);
    try {
        QUndoStack stack;
        Map map(&stack);
        stack.push(new QUndoCommand);
        map.selectObject(QStringLiteral("record:1"));
        stack.push(new QUndoCommand);
        require(!map.selectedObject().isEmpty(), "new edits retain selection");
        stack.undo();
        require(map.selectedObject().isEmpty(), "Undo invalidates an index selection");
        map.selectObject(QStringLiteral("record:1"));
        stack.redo();
        require(map.selectedObject().isEmpty(), "Redo invalidates an index selection");

        Bytes bytes;
        rl::editors::HexView view(&bytes);
        view.resize(200, 160);
        view.show();
        app.processEvents();
        view.horizontalScrollBar()->setValue(view.horizontalScrollBar()->maximum());
        view.goToOffset(0);
        const int first = view.horizontalScrollBar()->value();
        require(first < view.horizontalScrollBar()->maximum(), "Go to reveals the leftmost byte");
        view.goToOffset(15);
        require(view.horizontalScrollBar()->value() > first, "navigation reveals the rightmost byte");

    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
    return 0;
}
