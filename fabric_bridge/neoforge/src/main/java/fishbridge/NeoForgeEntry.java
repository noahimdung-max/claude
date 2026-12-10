package fishbridge;

import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.PauseScreen;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.fml.ModContainer;
import net.neoforged.fml.common.Mod;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.ScreenEvent;
import net.neoforged.neoforge.common.NeoForge;

/** 네오포지 시작점: 매 틱 FishBridge.onTick + 매크로 연결 중엔 '창이 뒤로 가면 일시정지' 막기 (패브릭은 mixin 으로 같은 일). */
@Mod(value = "fishbridge", dist = Dist.CLIENT)
public final class NeoForgeEntry {
	public NeoForgeEntry(ModContainer container) {
		FishBridge.start("neoforge", container.getModInfo().getVersion().toString());
		NeoForge.EVENT_BUS.addListener(ClientTickEvent.Pre.class, e -> FishBridge.onTick(Minecraft.getInstance()));
		NeoForge.EVENT_BUS.addListener(ScreenEvent.Opening.class, e -> {
			if (e.getNewScreen() instanceof PauseScreen && FishBridge.macroConnected() && !Minecraft.getInstance().isWindowActive()) {
				e.setCanceled(true);
			}
		});
	}
}
