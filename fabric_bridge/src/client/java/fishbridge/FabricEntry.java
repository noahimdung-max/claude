package fishbridge;

import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.loader.api.FabricLoader;

/** 패브릭 시작점. 매 틱 호출·자동 일시정지 막기는 mixin/MinecraftTickMixin. */
public class FabricEntry implements ClientModInitializer {
	@Override
	public void onInitializeClient() {
		String ver = FabricLoader.getInstance().getModContainer("fishbridge")
			.map(m -> m.getMetadata().getVersion().getFriendlyString()).orElse("?");
		FishBridge.start("fabric", ver);
	}
}
