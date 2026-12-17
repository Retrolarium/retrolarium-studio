#pragma once

#include <QComboBox>

namespace rl::ui {

// Used by both Studio and Setup. Only readable choices reach the caller.
class LanguagePicker final : public QComboBox {
    Q_OBJECT

public:
    explicit LanguagePicker(const QString& current, QWidget* parent = nullptr);

signals:
    void languageSelected(const QString& code);

protected:
    void keyPressEvent(QKeyEvent* event) override;

private:
    int accepted_ = 0;
};

}  // namespace rl::ui
