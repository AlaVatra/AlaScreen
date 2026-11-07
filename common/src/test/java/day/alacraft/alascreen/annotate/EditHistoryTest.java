package day.alacraft.alascreen.annotate;

import org.junit.jupiter.api.Test;

import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

// @implements TC-SCR-017
class EditHistoryTest {

    private static Stroke arrow(float x) {
        return new Stroke(Tool.ARROW, 0xFFFF5555, 0.008F,
                List.of(new Stroke.Point(x, 0.1F), new Stroke.Point(x, 0.9F)));
    }

    private static final Crop LEFT_HALF = new Crop(0.0F, 0.0F, 0.5F, 1.0F);
    private static final Crop TOP_HALF = new Crop(0.0F, 0.0F, 1.0F, 0.5F);

    @Test
    void redoPutsBackExactlyWhatUndoTookInReverseOrder() {
        EditHistory edits = new EditHistory();
        Stroke first = arrow(0.2F);
        Stroke second = arrow(0.4F);
        edits.draw(first);
        edits.crop(LEFT_HALF);
        edits.draw(second);

        assertTrue(edits.undo());
        assertTrue(edits.undo());
        assertEquals(List.of(first), edits.strokes());
        assertNull(edits.crop(), "the crop came off with the second undo");

        assertTrue(edits.redo());
        assertEquals(LEFT_HALF, edits.crop(), "the crop comes back first: it was undone last");
        assertEquals(List.of(first), edits.strokes());

        assertTrue(edits.redo());
        assertEquals(List.of(first, second), edits.strokes());
        assertFalse(edits.redo(), "nothing left to redo");
        assertFalse(edits.canRedo());
    }

    @Test
    void aNewMarkAfterUndoDropsWhatCouldHaveBeenRedone() {
        EditHistory edits = new EditHistory();
        edits.draw(arrow(0.2F));
        edits.undo();
        assertTrue(edits.canRedo());

        edits.draw(arrow(0.6F));

        assertFalse(edits.canRedo(), "redo would re-apply a mark onto a picture it was never made on");
        assertEquals(1, edits.strokes().size());
    }

    @Test
    void aNewCropAfterUndoAlsoDropsTheRedo() {
        EditHistory edits = new EditHistory();
        edits.draw(arrow(0.2F));
        edits.undo();

        assertTrue(edits.crop(TOP_HALF));

        assertFalse(edits.canRedo());
    }

    @Test
    void undoingACropChangeRestoresThePreviousCropNotNone() {
        EditHistory edits = new EditHistory();
        edits.crop(LEFT_HALF);
        edits.crop(TOP_HALF);

        edits.undo();
        assertEquals(LEFT_HALF, edits.crop());

        edits.redo();
        assertEquals(TOP_HALF, edits.crop());
    }

    @Test
    void anUnchangedCropIsNotAnEntry() {
        EditHistory edits = new EditHistory();
        edits.crop(LEFT_HALF);

        assertFalse(edits.crop(LEFT_HALF));
        assertFalse(edits.crop(new Crop(0.0F, 0.0F, 0.5F, 1.0F)), "an equal crop is the same crop");

        edits.undo();
        assertFalse(edits.canUndo(), "one real change, one entry");
    }

    @Test
    void clearForgetsMarksCropAndBothDirectionsOfHistory() {
        EditHistory edits = new EditHistory();
        edits.draw(arrow(0.2F));
        edits.draw(arrow(0.4F));
        edits.crop(LEFT_HALF);
        edits.undo();

        edits.clear();

        assertFalse(edits.hasMarksOrCrop());
        assertFalse(edits.canUndo());
        assertFalse(edits.canRedo());
        assertTrue(edits.markup().isEmpty());
    }

    @Test
    void undoAndRedoOnAnEmptyHistoryChangeNothing() {
        EditHistory edits = new EditHistory();

        assertFalse(edits.undo());
        assertFalse(edits.redo());
        assertTrue(edits.markup().isEmpty());
    }

    @Test
    void theMarkupIsASnapshotNotALiveView() {
        EditHistory edits = new EditHistory();
        edits.draw(arrow(0.2F));
        Markup sent = edits.markup();

        edits.draw(arrow(0.4F));

        assertEquals(1, sent.strokes().size(), "what was handed to the upload must not change behind its back");
    }
}
