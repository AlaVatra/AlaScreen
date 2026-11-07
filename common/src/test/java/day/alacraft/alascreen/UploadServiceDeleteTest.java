package day.alacraft.alascreen;

import day.alacraft.alascreen.api.AlaScreenApi;
import day.alacraft.alascreen.api.ApiErrorCode;
import day.alacraft.alascreen.api.ApiException;
import day.alacraft.alascreen.history.UploadHistory;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.file.Path;
import java.util.concurrent.CompletionException;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Delete refusals that never reach the site. The address below cannot resolve,
 * so a test that did try the network would fail rather than pass by accident.
 */
// @implements TC-SCR-007
class UploadServiceDeleteTest {

    @TempDir
    Path dir;

    private UploadService service(UploadHistory history) {
        Config config = Config.load(dir.resolve("alascreen.json"));
        AlaScreenApi api = AlaScreenApi.builder("https://alascreen-test.invalid").build();
        return new UploadService(config, api, history, "26.3", "fabric");
    }

    @Test
    void anUploadWithoutATokenSaysSoInsteadOfBlamingTheApiToken() {
        UploadHistory history = new UploadHistory(dir.resolve("history.json"));
        history.add("abc123", "https://alacraft.day/en/screenshots/abc123", "", "shot.png");

        CompletionException thrown = assertThrows(CompletionException.class,
                () -> service(history).delete("abc123").join());

        ApiException api = assertInstanceOf(ApiException.class, thrown.getCause());
        assertEquals(ApiErrorCode.NO_DELETE_TOKEN, api.error().code(),
                "INVALID_TOKEN told the player to fix the API token in the config");
        assertTrue(history.findById("abc123").isPresent(), "a refused delete keeps the record");
    }

    @Test
    void anUnknownIdIsNotFound() {
        UploadHistory history = new UploadHistory(dir.resolve("history.json"));

        CompletionException thrown = assertThrows(CompletionException.class,
                () -> service(history).delete("nope").join());

        ApiException api = assertInstanceOf(ApiException.class, thrown.getCause());
        assertEquals(ApiErrorCode.NOT_FOUND, api.error().code());
    }
}
