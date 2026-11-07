package day.alacraft.alascreen.forge;

import com.mojang.blaze3d.platform.InputConstants;
import day.alacraft.alascreen.AlaScreen;
import day.alacraft.alascreen.BuildInfo;
import day.alacraft.alascreen.Config;
import day.alacraft.alascreen.UploadService;
import day.alacraft.alascreen.api.AlaScreenApi;
import day.alacraft.alascreen.history.UploadHistory;
import day.alacraft.alascreen.mc.CommandTree;
import day.alacraft.alascreen.mc.ShareController;
import net.minecraft.SharedConstants;
import net.minecraft.client.KeyMapping;
import net.minecraft.resources.Identifier;
import net.minecraftforge.client.event.RegisterClientCommandsEvent;
import net.minecraftforge.client.event.RegisterKeyMappingsEvent;
import net.minecraftforge.event.GameShuttingDownEvent;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.event.lifecycle.FMLLoadCompleteEvent;
import net.minecraftforge.fml.javafmlmod.FMLJavaModLoadingContext;
import net.minecraftforge.fml.loading.FMLPaths;

import java.nio.file.Path;

/**
 * MinecraftForge entrypoint.
 *
 * <p>The third mirror image, of {@code AlaScreenFabric} and {@code AlaScreenNeoForge}:
 * the same steps in the same order, differing only where the loaders genuinely
 * differ. Everything a player interacts with lives in {@code common} and
 * {@code common-mc} and is compiled into all three jars from the same source.
 *
 * <p><b>What differs from NeoForge, and nothing else</b> (javap of Forge 65.1.5
 * and 66.1.0, SCREEN-020):
 * <ol>
 *   <li>EventBus 7: every event carries its own static {@code BUS}, and a
 *       listener is {@code X.BUS.addListener(...)}; mod-bus events are reached
 *       through {@code getBus(ctx.getModBusGroup())};</li>
 *   <li>no {@code registerCategory}: vanilla's {@code Category.register} already
 *       adds the category to the sort order, and Forge's patch to
 *       {@code KeyMapping} accepts it from there;</li>
 *   <li>no "client started" event. The limits are asked for when loading
 *       completes, the last lifecycle step before the title screen - still not
 *       in the constructor, where a network call would delay mod loading, and
 *       the request itself is asynchronous;</li>
 *   <li>the mod is client-only through {@code clientSideOnly=true} in mods.toml,
 *       which makes a dedicated server skip the jar instead of constructing it
 *       (a server reaching the KeyMapping below would crash);</li>
 *   <li>the mixin config is declared in the jar manifest ({@code MixinConfigs}),
 *       because Forge does not read {@code [[mixins]]} from mods.toml.</li>
 * </ol>
 */
@Mod(AlaScreen.MOD_ID)
public class AlaScreenForge {

    private static Config config;
    private static ShareController controller;
    private static AlaScreenApi api;
    private static UploadService service;

    private static final KeyMapping.Category CATEGORY =
            KeyMapping.Category.register(Identifier.fromNamespaceAndPath(AlaScreen.MOD_ID, "main"));

    /** F7 by default, matching the other loaders. Verified free against the 26.2 and 26.3 jars. */
    private static final KeyMapping SHARE_KEY = new KeyMapping(
            "key.alascreen.capture",
            InputConstants.KEY_F7,
            CATEGORY);

    public AlaScreenForge(FMLJavaModLoadingContext context) {
        Path configFile = FMLPaths.CONFIGDIR.get().resolve(AlaScreen.MOD_ID + ".json");
        Path screenshots = FMLPaths.GAMEDIR.get().resolve("screenshots");

        // As on the other loaders: everything the mod writes hangs off the
        // loader's config directory, so an instance manager that moves it takes
        // the delete tokens along.
        Path dataDirectory = FMLPaths.CONFIGDIR.get().resolve(AlaScreen.MOD_ID);

        config = Config.load(configFile);

        api = buildApi(config, minecraftVersion());

        service = new UploadService(
                config,
                api,
                new UploadHistory(dataDirectory.resolve("history.json")),
                minecraftVersion(),
                "forge");

        controller = new ShareController(config, service, configFile, screenshots);

        RegisterKeyMappingsEvent.BUS.addListener(AlaScreenForge::registerKeys);
        RegisterClientCommandsEvent.BUS.addListener(AlaScreenForge::registerCommands);
        TickEvent.ClientTickEvent.Post.BUS.addListener(AlaScreenForge::onClientTick);
        FMLLoadCompleteEvent.getBus(context.getModBusGroup()).addListener(AlaScreenForge::onLoadComplete);
        GameShuttingDownEvent.BUS.addListener(AlaScreenForge::onGameShuttingDown);

        AlaScreen.LOGGER.info("{} {} ready - press the Ala Screen key to share a screenshot with {}",
                AlaScreen.MOD_NAME, BuildInfo.version(), config.effectiveApiBaseUrl());
        AlaScreen.LOGGER.info("Config: {}", configFile);
    }

    private static void registerKeys(RegisterKeyMappingsEvent event) {
        event.register(SHARE_KEY);

        // As on the other loaders: the plaque names the key, so it has to be told which one.
        controller.useShareKey(SHARE_KEY);
    }

    /** {@code /alascreen}, from the same tree; the dispatcher carries vanilla's source type, as on NeoForge. */
    private static void registerCommands(RegisterClientCommandsEvent event) {
        event.getDispatcher().register(CommandTree.build(controller));
    }

    /** Poll at the end of the tick, as on the other loaders: {@code consumeClick()} stops a held key firing every frame. */
    private static void onClientTick(TickEvent.ClientTickEvent.Post event) {
        while (SHARE_KEY.consumeClick()) {
            controller.onShareKey(net.minecraft.client.Minecraft.getInstance());
        }

        controller.clientTick(net.minecraft.client.Minecraft.getInstance());
    }

    /** Ask the site for its limits, standing in for the "client started" event Forge does not have. No image and no identifier are sent. */
    private static void onLoadComplete(FMLLoadCompleteEvent event) {
        service.warmUp();
    }

    /** Let go of the HTTP client while there is still a shutdown to do it in, so an upload in flight gets its grace. */
    private static void onGameShuttingDown(GameShuttingDownEvent event) {
        api.close();
    }

    /** {@link Config#effectiveApiBaseUrl()} already stands the default in for an address that cannot be used. */
    private static AlaScreenApi buildApi(Config config, String minecraftVersion) {
        return AlaScreenApi.builder(config.effectiveApiBaseUrl())
                .userAgent(AlaScreenApi.userAgent(BuildInfo.version(), minecraftVersion, "forge"))
                .source(BuildInfo.sourceTag())
                .apiToken(config.apiToken)
                .build();
    }

    /** The running Minecraft version, for the User-Agent we identify ourselves with. */
    private static String minecraftVersion() {
        return SharedConstants.getCurrentVersion().name();
    }

    public static Config config() {
        return config;
    }
}
