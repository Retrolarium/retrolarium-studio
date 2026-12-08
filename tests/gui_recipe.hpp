#pragma once

#include <QJsonArray>
#include <QJsonObject>
#include <QStringList>
#include <stdexcept>

namespace rl::gui_recipe {

inline QJsonValue at(QJsonValue value, const QStringList& path) {
    for (const auto& key : path) {
        if (value.isArray()) {
            bool numeric = false;
            const int index = key.toInt(&numeric);
            const auto array = value.toArray();
            if (!numeric || index < 0 || index >= array.size())
                throw std::runtime_error("Recipe index is outside the original semantic state");
            value = array.at(index);
        } else {
            const auto object = value.toObject();
            if (!object.contains(key))
                throw std::runtime_error("Recipe key is missing from the original semantic state");
            value = object.value(key);
        }
    }
    return value;
}

inline QJsonValue transform(const QJsonValue& original, const QJsonObject& instruction) {
    const QString kind = instruction.value(QStringLiteral("kind")).toString();
    const int index = instruction.value(QStringLiteral("index")).toInt(-1);
    const int delta = instruction.value(QStringLiteral("delta")).toInt();
    if (delta == 0) throw std::runtime_error("A recipe transformation must change its input");
    if (kind == QLatin1String("text-codepoint-delta")) {
        QString text = original.toString();
        if (!original.isString() || index < 0 || index >= text.size())
            throw std::runtime_error("Text transformation is outside the original cell");
        const int changed = text.at(index).unicode() + delta;
        if (changed < 32 || changed > 126)
            throw std::runtime_error("Text transformation must produce a printable glyph");
        text[index] = QChar(changed);
        return text;
    }
    if (kind == QLatin1String("hex-byte-delta")) {
        QStringList bytes = original.toString().split(QLatin1Char(' '));
        if (!original.isString() || index < 0 || index >= bytes.size())
            throw std::runtime_error("Encoded transformation is outside the original cell");
        bool valid = false;
        const int before = bytes.at(index).toInt(&valid, 16);
        if (!valid || bytes.at(index).size() != 2 || before + delta < 0 || before + delta > 255)
            throw std::runtime_error("Encoded transformation has an invalid byte");
        bytes[index] = QStringLiteral("%1").arg(before + delta, 2, 16, QLatin1Char('0')).toUpper();
        return bytes.join(QLatin1Char(' '));
    }
    throw std::runtime_error("Unsupported recipe transformation");
}

// Original values are read only from the opened private project. This resolved
// recipe stays in local evidence; public fixtures hold operations and hashes.
inline QJsonObject resolve(QJsonObject edit, const QJsonObject& state) {
    const QString op = edit.value(QStringLiteral("operation")).toString();
    const auto number = [&edit](const char* key) { return QString::number(edit.value(QLatin1String(key)).toInt()); };
    QStringList path;
    if (op == QLatin1String("table-cell")) path = QStringList{QStringLiteral("cells"), number("row"), number("column")};
    else if (op == QLatin1String("tile-pixel") || op == QLatin1String("tile-fill"))
        path = QStringList{
            QStringLiteral("tiles"), number("tile"),
            QString::number(edit.value(QStringLiteral("y")).toInt() * 8 + edit.value(QStringLiteral("x")).toInt())};
    else if (op == QLatin1String("map-brush-cell") || op == QLatin1String("map-toolbar-cell"))
        path = QStringList{QStringLiteral("cells"), number("y"), number("x")};
    else if (op == QLatin1String("inspector-field") || op == QLatin1String("composition-inspector"))
        path = QStringList{QStringLiteral("fields"), edit.value(QStringLiteral("field")).toString()};
    else if (op == QLatin1String("palette-channel")) path = QStringList{QStringLiteral("channels"), number("channel")};
    else if (op == QLatin1String("palette-color"))
        path = QStringList{QStringLiteral("rows"), number("row"), QStringLiteral("values"), number("entry")};
    else if (op == QLatin1String("composition-field")) {
        const auto pieces = state.value(QStringLiteral("pieces")).toArray();
        for (int i = 0; i < pieces.size(); ++i)
            if (pieces.at(i).toObject().value(QStringLiteral("id")) == edit.value(QStringLiteral("piece")))
                path = QStringList{QStringLiteral("pieces"), QString::number(i), QStringLiteral("label")};
    } else if (op == QLatin1String("sequence-note") || op == QLatin1String("sequence-length")) {
        const auto channels = state.value(QStringLiteral("channels")).toArray();
        for (int c = 0; c < channels.size(); ++c) {
            const auto channel = channels.at(c).toObject();
            if (channel.value(QStringLiteral("id")) != edit.value(QStringLiteral("channel"))) continue;
            const auto notes = channel.value(QStringLiteral("notes")).toArray();
            for (int n = 0; n < notes.size(); ++n)
                if (notes.at(n).toObject().value(QStringLiteral("id")) == edit.value(QStringLiteral("note")))
                    path = QStringList{
                        QStringLiteral("channels"), QString::number(c), QStringLiteral("notes"), QString::number(n),
                        op == QLatin1String("sequence-length") ? QStringLiteral("length") : QStringLiteral("pitch")};
        }
    }
    if (!path.isEmpty() && !edit.contains(QStringLiteral("old"))) edit.insert(QStringLiteral("old"), at(state, path));
    if (edit.contains(QStringLiteral("new_transform")) && !edit.contains(QStringLiteral("new")))
        edit.insert(QStringLiteral("new"),
                    transform(at(state, path), edit.value(QStringLiteral("new_transform")).toObject()));
    if (edit.contains(QStringLiteral("balance_frame")) && !edit.contains(QStringLiteral("balance_old")))
        edit.insert(QStringLiteral("balance_old"),
                    at(state, {QStringLiteral("frame_sequence"), number("balance_frame")}).toString().toInt());
    QJsonArray changes;
    for (const auto& value : edit.value(QStringLiteral("state_changes")).toArray()) {
        auto change = value.toObject();
        QStringList address;
        for (const auto& part : change.value(QStringLiteral("path")).toArray()) address.append(part.toString());
        if (!change.contains(QStringLiteral("old"))) change.insert(QStringLiteral("old"), at(state, address));
        if (change.contains(QStringLiteral("new_transform")) && !change.contains(QStringLiteral("new")))
            change.insert(QStringLiteral("new"),
                          transform(at(state, address), change.value(QStringLiteral("new_transform")).toObject()));
        changes.append(change);
    }
    if (edit.contains(QStringLiteral("state_changes"))) edit.insert(QStringLiteral("state_changes"), changes);
    QJsonArray labels;
    for (const auto& value : edit.value(QStringLiteral("object_labels")).toArray()) {
        auto label = value.toObject();
        for (const auto& item : state.value(QStringLiteral("objects")).toArray())
            if (item.toObject().value(QStringLiteral("id")) == label.value(QStringLiteral("id")) &&
                !label.contains(QStringLiteral("old")))
                label.insert(QStringLiteral("old"), item.toObject().value(QStringLiteral("label")));
        labels.append(label);
    }
    if (edit.contains(QStringLiteral("object_labels"))) edit.insert(QStringLiteral("object_labels"), labels);
    return edit;
}

}  // namespace rl::gui_recipe
