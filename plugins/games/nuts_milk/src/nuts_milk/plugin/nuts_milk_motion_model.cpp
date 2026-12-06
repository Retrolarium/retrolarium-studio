#include "nuts_milk/plugin/nuts_milk_motion_model.hpp"

#include "nes/bundle.hpp"
#include "nes/palette.hpp"
#include "nuts_milk/plugin/nuts_milk_session.hpp"

#include <QJsonArray>
#include <algorithm>

namespace rl::nuts_milk {
namespace {
constexpr int kFrameCount = 48;
constexpr int kPhaseSize = 24;
constexpr int kBaseCpuAddress = 0xCAC0;
constexpr int kObservedDeltas[] = {-4, -2, -1, 0, 1, 2, 4};

bool observedDelta(int value) {
    return std::find(std::begin(kObservedDeltas), std::end(kObservedDeltas), value) != std::end(kObservedDeltas);
}

QColor rgb(int index) { return QColor::fromRgb(nes::masterColor(index)); }

QString signedPixels(int value) {
    return QStringLiteral("%1%2 px/update").arg(value > 0 ? QStringLiteral("+") : QString(), QString::number(value));
}
}  // namespace

NutsMilkMotionModel::NutsMilkMotionModel(NutsMilkSession* session, QString sequence)
    : CompositionModel(session), session_(session), sequence_(std::move(sequence)) {
    connect(session_, &sdk::Session::contentChanged, this, &sdk::EditorModel::contentChanged);
}

QJsonObject NutsMilkMotionModel::animation() const {
    for (const auto& value : session_->nativePreview().value(QStringLiteral("animations")).toArray()) {
        const auto item = value.toObject();
        if (item.value(QStringLiteral("id")).toString() == sequence_) return item;
    }
    return {};
}
QString NutsMilkMotionModel::title() const {
    return sequence_.isEmpty() ? tr("Helicopter") : animation().value(QStringLiteral("label")).toString();
}

QJsonObject NutsMilkMotionModel::motionResource() const {
    return session_->bundle().resource(QStringLiteral("actor-motion"));
}

QJsonObject NutsMilkMotionModel::actorConfiguration() const {
    const QJsonArray records =
        session_->bundle().resource(QStringLiteral("actor-configurations")).value(QStringLiteral("records")).toArray();
    if (variant_ < 0 || variant_ >= records.size()) return {};
    return records.at(variant_).toObject();
}

QVector<int> NutsMilkMotionModel::deltas() const {
    return nes::intsOf(motionResource().value(QStringLiteral("deltas")));
}

int NutsMilkMotionModel::motionIndex(int update) const {
    const int start = actorConfiguration().value(QStringLiteral("motion_cursor")).toInt(variant_ == 0 ? 0 : kPhaseSize);
    return (start + update + 1) % kFrameCount;
}

int NutsMilkMotionModel::cumulativeY() const {
    const QVector<int> values = deltas();
    int result = 0;
    for (int update = 0; update <= frame_; ++update) result += values.value(motionIndex(update));
    return result;
}

int NutsMilkMotionModel::baseTile() const {
    return actorConfiguration().value(QStringLiteral("sprite_tile_base")).toInt();
}

int NutsMilkMotionModel::attributes() const {
    return actorConfiguration().value(QStringLiteral("sprite_palette")).toInt();
}

QImage NutsMilkMotionModel::render() const {
    QImage image(canvasSize(), QImage::Format_ARGB32);
    const QVector<int> palette = session_->bundle().tableValues(QStringLiteral("main-palettes"));
    const int backdrop = palette.value(0, 0x0F);
    image.fill(Qt::transparent);

    if (!sequence_.isEmpty()) {
        const auto data = animation();
        const auto bases = data.value(QStringLiteral("bases")).toArray();
        const int base = bases.at(frame_).toInt();
        int offset = 0;
        const auto deltas = data.value(QStringLiteral("y_deltas")).toArray();
        for (int i = 0; i <= frame_ && i < deltas.size(); ++i) offset += deltas.at(i).toInt();
        const int first = 16 + data.value(QStringLiteral("palette")).toInt() * 4;
        const int columns = data.value(QStringLiteral("width_tiles")).toInt(2);
        const int rows = data.value(QStringLiteral("height_tiles")).toInt(2);
        for (int part = 0; part < columns * rows; ++part) {
            const auto pixels = session_->bundle().tilePixels(QStringLiteral("graphics"),
                                                              base + part % columns + (part / columns) * 0x10);
            for (int y = 0; y < 8; ++y)
                for (int x = 0; x < 8; ++x) {
                    const int pen = pixels.value(y * 8 + x);
                    const QPoint at((canvasSize().width() - columns * 8) / 2 + part % columns * 8 + x,
                                    16 + offset + part / columns * 8 + y);
                    if (pen && image.rect().contains(at))
                        image.setPixelColor(at, rgb(palette.value(first + pen, backdrop)));
                }
        }
        return image;
    }
    const auto phases = session_->nativePreview().value(QStringLiteral("motion_tile_phases")).toArray();
    const int tilePhase = phases.at(frame_ % phases.size()).toInt();
    const int tile = (baseTile() & 0xF8) | tilePhase;
    const int paletteBase = 16 + (attributes() & 3) * 4;
    const int top = 56 + cumulativeY();  // Fits the proven ±52 px path plus the 16 px sprite.
    const int tileIds[] = {tile, tile + 1, tile + 0x10, tile + 0x11};
    for (int part = 0; part < 4; ++part) {
        const QVector<quint8> pixels = session_->bundle().tilePixels(QStringLiteral("graphics"), tileIds[part]);
        const QPoint origin(8 + (part % 2) * 8, top + (part / 2) * 8);
        for (int y = 0; y < 8; ++y) {
            for (int x = 0; x < 8; ++x) {
                const int pen = pixels.value(y * 8 + x);
                const QPoint at = origin + QPoint(x, y);
                if (pen != 0 && image.rect().contains(at))
                    image.setPixelColor(at, rgb(palette.value(paletteBase + pen, backdrop)));
            }
        }
    }
    return image;
}

sdk::Inspection NutsMilkMotionModel::inspect() const {
    sdk::Inspection result;
    if (!sequence_.isEmpty()) {
        result.kicker = tr("NES native CHR frames");
        result.title = title();
        result.note =
            tr("Frame mappings are extracted from the original ROM. Edit their shared pixel artwork in Graphics. State "
               "selection and frame order are read only; playback cadence is for inspection.");
        return result;
    }
    const int index = motionIndex(frame_);
    const int value = deltas().value(index);
    result.kicker = tr("NES OAM · 2×2 sprite");
    result.title = tr("Update %1 · table index %2").arg(frame_ + 1).arg(index);
    result.note =
        tr("Per-update signed Y delta added to the current $0700 OAM Y byte. The "
           "canvas normalizes that starting Y to "
           "show the full relative path; the game keeps its native 8-bit OAM "
           "addition. The selected OAM configuration supplies direction, initial "
           "X, sprite tile base, motion cursor and palette. This preview shows the "
           "relative Y path and normalizes horizontal position; it does not "
           "simulate the actor's horizontal sweep. Playback uses a normalized "
           "inspection cadence, not a measured game-time rate.");
    const QJsonObject configuration = actorConfiguration();
    const int direction = configuration.value(QStringLiteral("direction")).toInt();
    sdk::Field directionField;
    directionField.key = QStringLiteral("config_direction");
    directionField.label = tr("Initial horizontal direction");
    directionField.type = sdk::Field::Type::ReadOnly;
    directionField.value = direction == 0 ? tr("Left (decrement X)") : tr("Right (increment X)");
    result.fields << directionField;
    sdk::Field xField;
    xField.key = QStringLiteral("config_start_x");
    xField.label = tr("Initial left-tile OAM X");
    xField.type = sdk::Field::Type::ReadOnly;
    xField.value = QStringLiteral("$%1")
                       .arg(configuration.value(QStringLiteral("start_x")).toInt(variant_ == 0 ? 0xF0 : 0), 2, 16,
                            QLatin1Char('0'))
                       .toUpper();
    result.fields << xField;
    sdk::Field tileField;
    tileField.key = QStringLiteral("config_sprite_tile");
    tileField.label = tr("Initial 2×2 sprite base tile");
    tileField.type = sdk::Field::Type::ReadOnly;
    tileField.value = QStringLiteral("$%1").arg(baseTile(), 2, 16, QLatin1Char('0')).toUpper();
    result.fields << tileField;
    sdk::Field paletteField;
    paletteField.key = QStringLiteral("config_sprite_palette");
    paletteField.label = tr("Sprite palette index");
    paletteField.type = sdk::Field::Type::ReadOnly;
    paletteField.value = attributes();
    result.fields << paletteField;
    sdk::Field delta;
    delta.key = QStringLiteral("delta_y");
    delta.label = tr("Y delta");
    delta.type = sdk::Field::Type::Integer;
    delta.value = value;
    delta.minimum = -4;
    delta.maximum = 4;
    delta.hint = tr("observed values only");
    result.fields << delta;
    sdk::Field address;
    address.key = QStringLiteral("table_index");
    address.label = tr("Motion table index");
    address.type = sdk::Field::Type::ReadOnly;
    address.value = QStringLiteral("$%1").arg(kBaseCpuAddress + index, 4, 16, QLatin1Char('0')).toUpper();
    result.fields << address;

    const QJsonArray sourceBytes = motionResource().value(QStringLiteral("source_bytes")).toArray();
    const QVector<int> current = deltas();
    QStringList otherChanges;
    for (int i = 0; i < current.size() && i < sourceBytes.size(); ++i) {
        if (i == index) continue;
        const int original = sourceBytes.at(i).toInt();
        const int signedOriginal = original >= 0x80 ? original - 0x100 : original;
        if (current.at(i) != signedOriginal)
            otherChanges << tr("$%1: %2 → %3")
                                .arg(kBaseCpuAddress + i, 4, 16, QLatin1Char('0'))
                                .arg(signedPixels(signedOriginal), signedPixels(current.at(i)));
    }
    sdk::Field compensation;
    compensation.key = QStringLiteral("balance_steps");
    compensation.label = tr("Other changed steps");
    compensation.type = sdk::Field::Type::ReadOnly;
    compensation.value = otherChanges.isEmpty() ? tr("None") : otherChanges.join(QStringLiteral("; "));
    result.fields << compensation;
    return result;
}

bool NutsMilkMotionModel::setField(const QString& key, const QVariant& value, QString* error) {
    if (!sequence_.isEmpty()) return false;
    if (key != QLatin1String("delta_y")) return CompositionModel::setField(key, value, error);
    bool ok = false;
    const int wanted = value.toInt(&ok);
    const QVector<int> before = deltas();
    const int index = motionIndex(frame_);
    if (!ok || !observedDelta(wanted)) {
        if (error)
            *error =
                tr("Choose one of the observed signed Y deltas: −4, −2, −1, 0, "
                   "1, 2 or 4.");
        return false;
    }
    const int change = wanted - before.value(index);
    if (change == 0) return true;

    const int phaseStart = (index / kPhaseSize) * kPhaseSize;
    int balance = -1;
    int balancedValue = 0;
    for (int step = 1; step < kPhaseSize; ++step) {
        const int candidate = phaseStart + ((index - phaseStart + step) % kPhaseSize);
        const int candidateValue = before.value(candidate) - change;
        if (observedDelta(candidateValue)) {
            balance = candidate;
            balancedValue = candidateValue;
            break;
        }
    }
    if (balance < 0) {
        if (error)
            *error =
                tr("No later observed motion step can balance this edit within "
                   "its 24-update phase.");
        return false;
    }

    QVector<int> after = before;
    after[index] = wanted;
    after[balance] = balancedValue;
    QJsonObject resource = motionResource();
    QJsonArray encoded;
    for (int delta : after) encoded.append(delta);
    resource.insert(QStringLiteral("deltas"), encoded);
    return session_->editBundle(
        tr("Adjust actor Y motion · balance table index %1").arg(balance),
        [resource](nes::Bundle& bundle) { bundle.setResource(QStringLiteral("actor-motion"), resource); }, error);
}

QVector<sdk::CompositionFrame> NutsMilkMotionModel::frames() const {
    QVector<sdk::CompositionFrame> result;
    if (!sequence_.isEmpty()) {
        const auto bases = animation().value(QStringLiteral("bases")).toArray();
        for (int i = 0; i < bases.size(); ++i)
            result << sdk::CompositionFrame{QString::number(i), tr("Frame %1").arg(i + 1),
                                            nes::hex(bases.at(i).toInt())};
        return result;
    }
    const QVector<int> values = deltas();
    result.reserve(kFrameCount);
    for (int update = 0; update < kFrameCount; ++update) {
        const int index = motionIndex(update);
        sdk::CompositionFrame frame;
        frame.id = QString::number(update);
        frame.label = tr("Update %1").arg(update + 1, 2, 10, QLatin1Char('0'));
        frame.detail = QString::number(values.value(index));
        result << frame;
    }
    return result;
}

void NutsMilkMotionModel::setCurrentFrame(int frame) {
    if (frame < 0 || frame >= frames().size() || frame == frame_) return;
    frame_ = frame;
    emit selectionChanged();
    emit contentChanged();
}

int NutsMilkMotionModel::frameDurationMs(int frame) const {
    Q_UNUSED(frame);
    return 100;  // Inspector preview cadence only; the engine's wall-clock update
                 // rate is not asserted here.
}

QVector<sdk::ViewOption> NutsMilkMotionModel::viewOptions() const {
    if (!sequence_.isEmpty()) return {};
    sdk::ViewOption variant;
    variant.key = QStringLiteral("variant");
    variant.label = tr("OAM configuration");
    variant.choices << tr("Configuration A (anchor OAM X < $78)") << tr("Configuration B (anchor OAM X >= $78)");
    variant.value = variant.choices.value(variant_);
    return {variant};
}

void NutsMilkMotionModel::setViewOption(const QString& key, const QString& value) {
    if (key != QLatin1String("variant")) return;
    const int next = value == tr("Configuration B (anchor OAM X >= $78)")  ? 1
                     : value == tr("Configuration A (anchor OAM X < $78)") ? 0
                                                                           : -1;
    if (next < 0 || next == variant_) return;
    variant_ = next;
    emit selectionChanged();
    emit contentChanged();
}

QString NutsMilkMotionModel::statusText() const {
    if (!sequence_.isEmpty()) return tr("Native frame %1 of %2 · shared CHR").arg(frame_ + 1).arg(frames().size());
    return tr("$CAC0 · 48 signed Y deltas · %1")
        .arg(variant_ == 0 ? tr("configuration A (anchor OAM X < $78)") : tr("configuration B (anchor OAM X >= $78)"));
}

}  // namespace rl::nuts_milk
