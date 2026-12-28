#pragma once

#include <QLineEdit>
#include <QPointer>
#include <QVariant>
#include <utility>
#include <functional>

namespace rl::ui {

// Let a project command ask the model before a focus change destroys a cell
// editor. A validator alone cannot check constraints such as encoded length.
struct ProjectInput {
    std::function<bool()> apply;
};

}  // namespace rl::ui

Q_DECLARE_METATYPE(rl::ui::ProjectInput)

namespace rl::ui {

inline void bindProjectInput(QLineEdit* edit, std::function<bool()> apply) {
    edit->setProperty("projectInput", true);
    edit->setProperty("projectCommit", QVariant::fromValue(ProjectInput{std::move(apply)}));
}

inline bool commitProjectInput(QLineEdit* edit) {
    if (!edit->isModified()) return true;
    const auto pending = edit->property("projectCommit").value<ProjectInput>();
    if (!pending.apply) return true;
    QPointer<QLineEdit> guard(edit);
    edit->setModified(false);
    if (pending.apply()) return true;
    if (guard) guard->setModified(true);
    return false;
}

}  // namespace rl::ui
