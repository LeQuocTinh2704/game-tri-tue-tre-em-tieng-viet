package se.tube42.kidsmem.view;

import com.badlogic.gdx.*;
import com.badlogic.gdx.math.*;
import com.badlogic.gdx.graphics.*;
import com.badlogic.gdx.graphics.g2d.*;
import com.badlogic.gdx.audio.*;
import com.badlogic.gdx.Input.*;

import se.tube42.lib.tweeny.*;
import se.tube42.lib.ks.*;
import se.tube42.lib.scene.*;
import se.tube42.lib.util.*;
import se.tube42.lib.item.*;
import se.tube42.lib.service.*;

import se.tube42.kidsmem.data.*;
import se.tube42.kidsmem.control.*;

import static se.tube42.kidsmem.data.Constants.*;
import static se.tube42.kidsmem.data.Assets.*;

// GameScene contains game view and sme of the game logic
public class GameScene extends Scene
implements MessageListener, TweenListener
{
	public static final int
		MSG_BOARD_CHECK = 0,
		MSG_FIREWORK = 1,
		MSG_END = 2,
		MSG_VOICE_CUE = 3
		;

	public static final int
		  COUNT_FIREWORKS = 12,
		  COUNT_PARTICLES = 12
          ;

	private int cntf; // firework turn variable
	private boolean sceneActive = false;
	private int roundEpoch = 0;
	private int checkEpoch = -1;
	private Job pendingFireworkJob = null, pendingEndJob = null, pendingVoiceJob = null;

	private Board board;
    private SpriteItem top;
	private Layer tile_layer;
	private ParticleLayer particle_layer;
    private GameStat text0, text1;

	private TileSprite []tiles;
	private FireworkItem []fireworks;

    public GameScene()
    {
    	super("game");

		this.board = new Board();
		this.cntf = 0;

		tiles = new TileSprite[COUNT_W * COUNT_H];
        for(int i = 0; i < tiles.length; i++)
			tiles[i] = new TileSprite(Assets.reg_tiles, Assets.reg_candy1);

        fireworks = new FireworkItem[COUNT_FIREWORKS];
        for(int i = 0; i < fireworks.length; i++)
            fireworks[i] = new FireworkItem();
		getLayer(0).add(fireworks);

		// bar and text stuff
		top = new SpriteItem(reg_rect);
		top.setColor(COLOR_BG2);

		text0 = new GameStat();
		text1 = new GameStat();
		text0.setAlignment(0, +0.5f);
		text1.setAlignment(-1, +0.5f);

		getLayer(1).add(top);
        getLayer(1).add(text0);
		getLayer(1).add(text1);

		particle_layer = new ParticleLayer();
		addLayer(particle_layer);

		tile_layer = getLayer(3);// tiles will go here
    }

    public void onShow()
    {
		sceneActive = true;
		top.set(BaseItem.ITEM_A, 0,1).configure(0.75f, TweenEquation.LINEAR);
		startRound();
	}

	private void startRound()
	{
		roundEpoch++;
		cancelPendingJobs();
		for(int i = 0; i < fireworks.length; i++)
			fireworks[i].stop();

		GameHelper.reset(board, tiles, Settings.size);
		positionBoard(UI.sw,UI.sh);

		tile_layer.clear();
		for(int i = 0; i < board.count; i++) {
			tile_layer.add(tiles[i]);
			tiles[i].setAlpha(0);
			tiles[i].animShow(true);
		}

		updateText();

		final GameProgression.GuidanceCue cue = World.progression.onRoundStart(
			Settings.sound, System.currentTimeMillis());
		scheduleVoiceCue(cue, 450L);
	}

	public void onHide()
	{
		sceneActive = false;
		roundEpoch++;
		cancelPendingJobs();
		for(int i = 0; i < fireworks.length; i++)
			fireworks[i].stop();
		ServiceProvider.stopVoice();
		top.set(BaseItem.ITEM_A, 1, 0).configure(0.25f, TweenEquation.LINEAR);
	}

	private void cancelPendingJobs()
	{
		if(pendingFireworkJob != null) {
			pendingFireworkJob.stop();
			pendingFireworkJob = null;
		}
		if(pendingEndJob != null) {
			pendingEndJob.stop();
			pendingEndJob = null;
		}
		if(pendingVoiceJob != null) {
			pendingVoiceJob.stop();
			pendingVoiceJob = null;
		}
	}

	private void scheduleVoiceCue(GameProgression.GuidanceCue cue, long delayMs)
	{
		if(cue == null || cue == GameProgression.GuidanceCue.NONE || !Settings.sound)
			return;
		if(pendingVoiceJob != null) {
			pendingVoiceJob.stop();
			pendingVoiceJob = null;
		}
		pendingVoiceJob = JobService.add(
			this, delayMs, MSG_VOICE_CUE, cue.ordinal(), Integer.valueOf(roundEpoch), null);
	}

	private void playGuidanceCue(GameProgression.GuidanceCue cue)
	{
		if(!sceneActive || !Settings.sound || cue == null)
			return;
		switch(cue) {
		case INTRO:
			ServiceProvider.playVoice(Assets.guide_intro);
			break;
		case MISMATCH:
			ServiceProvider.playVoiceOne(Assets.guide_mismatch);
			break;
		case ALMOST:
			ServiceProvider.playVoice(Assets.guide_almost);
			break;
		case WIN:
			ServiceProvider.playVoiceOne(Assets.guide_win);
			break;
		case TIER_NORMAL:
			ServiceProvider.playVoice(Assets.guide_tier_normal);
			break;
		case TIER_HARD:
			ServiceProvider.playVoice(Assets.guide_tier_hard);
			break;
		default:
			break;
		}
	}

    public void resize(int sw, int sh)
    {
		super.resize(sw, sh);
		positionBoard(sw, sh);
	}
	private void positionBoard(int sw, int sh)
	{
		final int h0 = Math.max(16, sh / 12);
        top.setPosition(0, 0, sh - h0);
        top.setSize(sw, h0);

		text0.setPosition(h0 / 2, sh - h0 / 2);
		text1.setPosition(sw - h0 / 2, sh - h0 / 2);

		// position tiles
		if(board.w == 0 || board.h == 0)
			return;

		sh -= h0;
		final int size = (~3) & (int)Math.min( 0.9f * sw / board.w, 0.9f * sh / board.h);
		final int gapx = sw / board.w - size;
		final int gapy = sh / board.h - size;

		for(int y = 0; y < board.h; y++) {
			for(int x = 0; x < board.w; x++) {
				final int n = x + y * board.w;
				tiles[ n].setSize(size,size);
				tiles[ n].setPosition(
					0.5f * gapx + x * (size + gapx),
					1.0f * gapy + y * (size + gapy));
			}
		}
    }

	// --------------------------------------------------

    public void onFinish(Item item, int index, int data)
    {
        onMessage(data, index, item, item);
    }

    public void onMessage(int msg, int data0, Object data1, Object sender)
    {
        if(!sceneActive)
            return;

        switch(msg) {
		case MSG_BOARD_CHECK:
			if(checkEpoch != roundEpoch)
				return;
			if(GameHelper.check(board)) {
				if(board.state == Board.STATE_WIN)
					gameWon();
				else
					tileWon();
			} else {
				tileLost();
			}
			updateText();
			break;

		case MSG_FIREWORK:
			if(!(data1 instanceof Integer) || ((Integer) data1).intValue() != roundEpoch)
				return;
			pendingFireworkJob = null;
			fireworks(data0);
			if(data0 <= 0) {
				pendingEndJob = JobService.add(
					this, 2500, MSG_END, 0, Integer.valueOf(roundEpoch), null);
			}
			break;

		case MSG_END:
			if(!(data1 instanceof Integer) || ((Integer) data1).intValue() != roundEpoch)
				return;
			pendingEndJob = null;
			for(int i = 0; i < fireworks.length; i++)
				fireworks[i].stop();
			if(World.progression.shouldContinueInGameAfterWin()) {
				startRound();
			} else {
				SceneHelper.showMenu();
			}
			break;

		case MSG_VOICE_CUE:
			if(!(data1 instanceof Integer) || ((Integer) data1).intValue() != roundEpoch)
				return;
			pendingVoiceJob = null;
			if(data0 >= 0 && data0 < GameProgression.GuidanceCue.values().length) {
				playGuidanceCue(GameProgression.GuidanceCue.values()[data0]);
			}
			break;
        }
	}

	private void fireworks(int level)
	{
		if(!sceneActive || level < 0)
			 return;

		final int cnt = RandomService.getInt(2) + 2;
		for(int i = 0; i < cnt; i++)  {
			cntf = (cntf + 1) % fireworks.length;
				fireworks[cntf].emit();
		}

		pendingFireworkJob = JobService.add(
			this, 500, MSG_FIREWORK, level - 1, Integer.valueOf(roundEpoch), null);
	}

	private void updateText()
	{
		if(board.cnt_total == 0) {
			text1.clear();
		} else {
			text1.setAnimatedText("" + (board.cnt_match * 100 / board.cnt_total) + "%");
		}

		final int best = Statistics.best[Settings.size];
		if(best > 0)
			text0.setAnimatedText("" + board.cnt_total + " (" + best + ")");
		else
			text0.setAnimatedText("" + board.cnt_total);
	}

	private void dropParticles(TileSprite t)
	{
		for(int i = 0; i < COUNT_PARTICLES; i++) {
			Particle p = particle_layer.create(0.3f + i * 0.05f, 0.7f + i * 0.2f);
			// p.attach(t);
			p.configure(reg_candy1, t.id, 0x20FFFFFF);

			p.setSize((int)(t.getW() / 2), (int)(t.getH() / 2));
			p.setPosition(
				t.getX() + t.getW() / 3,
				t.getY() + t.getH() / 3);

			p.setVelocity(
				RandomService.get(-200, +200),
				RandomService.get(-200, +400),
				RandomService.get(-720,+720));
			p.setAcceleration(
				RandomService.get(-50,+50),
				RandomService.get(-500, 0),
				RandomService.get(-90,+90));
		}
	}

	private void tileWon()
	{
		dropParticles(tiles[board.sel1]);
		dropParticles(tiles[board.sel2]);
		tiles[board.sel1].match();
		tiles[board.sel2].match();
		ServiceProvider.playOne(Assets.sound_yes);

		final int remainingPairs = (board.count / 2) - board.cnt_match;
		final GameProgression.GuidanceCue cue = World.progression.onMatch(
			Settings.sound, remainingPairs, board.cnt_total, System.currentTimeMillis());
		scheduleVoiceCue(cue, 900L);
	}

	private void tileLost()
	{
		ServiceProvider.playOne(Assets.sound_no);
		tiles[board.sel1].animFlip(false);
		tiles[board.sel2].animFlip(false);

		final GameProgression.GuidanceCue cue = World.progression.onMismatch(
			Settings.sound, System.currentTimeMillis());
		scheduleVoiceCue(cue, 950L);
	}
	private void gameWon()
	{
		// update stats under completed tier before progression
		Statistics.count[Settings.size]++;
		if(Statistics.best[Settings.size] == -1 || Statistics.best[Settings.size] > board.cnt_total) {
			Statistics.best[Settings.size] = board.cnt_total;
		}
		IOHelper.saveStatistics();

		final boolean tieredUp = World.progression.onRoundWon();

		// end sound and animation and fireworks
		ServiceProvider.play(Assets.sound_end);

		for(int i = 0; i < board.count; i++)
			tiles[i].animShow(false);

		final int repeats = (int)Math.max(1, Math.min(4, (5 * board.cnt_match)
			/ (1 + board.cnt_total)));

		fireworks(repeats); // MSG_END will be posted at end of fireworks

		final GameProgression.GuidanceCue cue = World.progression.onRoundWinCue(
			Settings.sound, tieredUp, System.currentTimeMillis());
		scheduleVoiceCue(cue, 1000L);
	}

	private void goBack()
	{
        SceneHelper.showMenu();
	}

	private int getTileAt(float x, float y)
    {
		for(int i = 0; i < board.count; i++)
            if(tiles[i].hit(x, y))
                return i;
        return -1;
    }

	public boolean type(int key, boolean down)
    {
        if(down) {
            if (key == Keys.BACK || key == Keys.ESCAPE) {
				goBack();
			}
		}
		return true;
	}

    public boolean touch(int ptr, int x, int y, boolean down, boolean drag)
    {
        if(down && !drag) {
			final int sel = getTileAt(x, y);
			if(sel == -1 || tiles[sel].getState() != TileSprite.STATE_HIDDEN)
				return false;

			if(!GameHelper.select(board, sel))
				return false;

			TweenNode tn = tiles[sel].animFlip(true);

			if(board.state == Board.STATE_SEL2) {
				checkEpoch = roundEpoch;
				tn.pause(0.6f).finish(this, MSG_BOARD_CHECK);
			}
			ServiceProvider.playOne(Assets.sound_hit);
			return true;
		}
        return false;
	}
}

