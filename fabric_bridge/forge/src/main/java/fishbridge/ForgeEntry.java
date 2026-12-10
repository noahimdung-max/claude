package fishbridge;

import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.PauseScreen;
import net.minecraftforge.api.distmarker.Dist;
import net.minecraftforge.client.event.ScreenEvent;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.javafmlmod.FMLJavaModLoadingContext;
import net.minecraftforge.fml.loading.FMLEnvironment;

/** 포지 시작점: 매 틱 FishBridge.onTick + 매크로 연결 중엔 '창이 뒤로 가면 일시정지' 막기 (패브릭은 mixin 으로 같은 일). */
@Mod("fishbridge")
public final class ForgeEntry {
	public ForgeEntry(FMLJavaModLoadingContext context) {
		if (FMLEnvironment.dist != Dist.CLIENT) {
			return;
		}
		FishBridge.start("forge", context.getContainer().getModInfo().getVersion().toString());
		TickEvent.ClientTickEvent.Pre.BUS.addListener(e -> FishBridge.onTick(Minecraft.getInstance()));
		ScreenEvent.Opening.BUS.addListener(ForgeEntry::onOpen);
	}

	private static boolean onOpen(ScreenEvent.Opening e) {
		return e.getNewScreen() instanceof PauseScreen && FishBridge.macroConnected() && !Minecraft.getInstance().isWindowActive();
	}
}
