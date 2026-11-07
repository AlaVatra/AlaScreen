package day.alacraft.alascreen.annotate;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Deque;
import java.util.List;
import java.util.Objects;
import java.util.Optional;

/**
 * The marks and the crop on the confirmation screen, with undo and redo.
 *
 * <p>Plain Java, apart from the panel that drives it, so the order of undo and
 * redo is tested without a game. Every action is one entry: Ctrl+Z takes back a
 * crop as readily as an arrow, and Ctrl+Y puts back exactly what Ctrl+Z took.
 *
 * <p>A new mark or crop after an undo drops whatever could have been redone,
 * as every editor does. Otherwise redo would re-apply an action on top of a
 * picture it was never made on.
 */
public final class EditHistory {

    private sealed interface Edit {
    }

    private record Drawn(Stroke stroke) implements Edit {
    }

    /** Either side is null when there was no crop. */
    private record Cropped(Crop before, Crop after) implements Edit {
    }

    private final List<Stroke> strokes = new ArrayList<>();
    private final Deque<Edit> done = new ArrayDeque<>();
    private final Deque<Edit> undone = new ArrayDeque<>();

    /** Null when the whole frame is kept. */
    private Crop crop;

    public void draw(Stroke stroke) {
        Objects.requireNonNull(stroke, "stroke");
        strokes.add(stroke);
        done.push(new Drawn(stroke));
        undone.clear();
    }

    /**
     * Set the crop, or remove it with null.
     *
     * @return false when nothing changed, so nothing was recorded
     */
    public boolean crop(Crop after) {
        if (Objects.equals(after, crop)) {
            return false;
        }

        done.push(new Cropped(crop, after));
        crop = after;
        undone.clear();
        return true;
    }

    /** @return false when there was nothing to undo */
    public boolean undo() {
        Edit edit = done.poll();

        if (edit == null) {
            return false;
        }

        switch (edit) {
            // Strokes are only ever appended, and undone in reverse order, so
            // the newest Drawn is always the last stroke.
            case Drawn drawn -> strokes.removeLast();
            case Cropped cropped -> crop = cropped.before();
        }

        undone.push(edit);
        return true;
    }

    /** @return false when there was nothing to redo */
    public boolean redo() {
        Edit edit = undone.poll();

        if (edit == null) {
            return false;
        }

        switch (edit) {
            case Drawn drawn -> strokes.add(drawn.stroke());
            case Cropped cropped -> crop = cropped.after();
        }

        done.push(edit);
        return true;
    }

    /** Marks and crop both, and the history with them: "start over" leaves the picture as it was taken. */
    public void clear() {
        strokes.clear();
        crop = null;
        done.clear();
        undone.clear();
    }

    public boolean canUndo() {
        return !done.isEmpty();
    }

    public boolean canRedo() {
        return !undone.isEmpty();
    }

    /** Read-only, in drawing order. */
    public List<Stroke> strokes() {
        return Collections.unmodifiableList(strokes);
    }

    /** Null when the whole frame is kept. */
    public Crop crop() {
        return crop;
    }

    public boolean hasMarksOrCrop() {
        return !strokes.isEmpty() || crop != null;
    }

    public Markup markup() {
        return new Markup(strokes, Optional.ofNullable(crop));
    }
}
