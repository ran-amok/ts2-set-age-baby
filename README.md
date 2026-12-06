
# SET AGE: BABY

This mod allows Sims to be aged to the infant life stage with cheats.

Download from the [releases page](https://github.com/ran-amok/ts2-infant-face-slider-unlock/releases).

Created with Claude Code. ASI compiled from source through GitHub Actions.

https://github.com/user-attachments/assets/03efd1e5-fe90-4494-be5a-945385721a0e

## REQUIREMENTS:
- Ultimate Collection, Legacy Collection, or disc-based install including Mansions & Gardens. Not tested under EA App/Origin.
- [Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases):
  * If you use [TS2-Extender](https://github.com/LazyDuchess/TS2-Extender) or other ASI mods, you should already have the appropriate DLL for the main game (but probably not Body Shop).
  * From the *Win32* section, you need **wininet.dll** for **Legacy Collection**, **dsound.dll** for **Ultimate Collection/disc**, and/or **version.dll** for **Body Shop.** 
  * If you are playing on Linux with Wine/Proton, you need an extra step to make Wine use the UAL DLL overrides instead of Wine's own versions. 
       - UC/disc: Key **dsound** → Value **n,b** or **Native, then Builtin**
       - Legacy: Key **wininet** → Value **n,b** or **Native, then Builtin**
       - Body Shop: Key **version**→ Value **n,b** or **Native, then Builtin**;
         - Plus Key **d3d9** → Value **n,b**  or **Native, then Builtin** if using Clean UI/Starship UI

	  This is where to find this setting, depending how you manage your game prefix:
    + winecfg: Libraries → New override for library
    + Lutris: Configure → Runner options → DLL overrides → Add
    + Bottles: Settings → DLL Overrides 
    + Steam Legacy: launch options → WINEDLLOVERRIDES="wininet=n,b" %command%

## INSTALLATION AND USAGE:
Drop **set-age-baby.asi** in the **TSBin folder** next to Sims2EP9.exe in your game installation path (NOT THE DOWNLOADS FOLDER). Most likely either The Sims 2 Legacy Collection\EP9\TSBin or The Sims 2 Ultimate Collection\Fun with Pets\SP9\TSBin.
As explained above, make sure you have Win32 wininet.dll or dsound.dll from [Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases).

**The ASI on its own does nothing visible. Two .package mods are available to reach the baby aging options - you can use one or both.**
- **set-age-baby.package** adds a Baby option to the vanilla Set Age cheat. This cheat is turned on with `agesimscheat on` in the cheat console - after enabling it, a Set Age option appears when clicking on a Sim. The Baby option only appears if you have both the package and the ASI.
- **SimBlender-baby.package** is, naturally, an edit of the Sim Blender, which adds an "Age to Baby" option. It also adds the option to age babies directly to other ages, so you don't have to rely on another Sim to age them up. (There's no aging animation, so they just kinda snap into the next age. Also, if you try to do this while they're in a crib/chair/being held by another Sim, they might get stuck. Force Error → Reset should fix them, but I recommend just putting the baby on the ground first.) It has the same GUID as the original Sim Blender, so don't use it alongside the original Blender or other edits. If you try to use this version *without* set-age-baby.asi, the "Age to Baby" button will crash the game. (tools/simblender-baby.py in the repo was the script used to generate this Sim Blender edit.)

The mod also generates a `set-age-baby.log` file next to the ASI. If you have problems, please send me the contents of that log!

## ISSUES
- The baby may end up without a scalp. If you have the [Maxis infant hairs](https://github.com/ran-amok/ts2-infant-face-slider-unlock/releases/download/v1.0.1/maxis_infant_hairs.package) from my baby sliders mod, or other custom infant hairs, you can use the Sim Blender or other mods to change the baby's appearance and give them a scalp/hair. Even if the baby does have a scalp, the Sim may be missing it again when you age them back up. Again, just Change Appearance to fix it.
- If you age a visitor down to a baby, they may start teleporting all over the place because they're trying to leave the lot and they can't.

### FIXED (HOPEFULLY 🙃)
If you're poking around in the code wondering what it's all about, a lot of it has to do with these issues that came up in development. If you still see any of these issues, please let me know (and share the set-age-baby.log file!)
- With the original Sim Blender or the unmodded agesimscheat, married/engaged Sims aged down will keep their wedding/engagement rings. When this happens with a baby, the ring ends up floating underneath the baby. So a check was added to the age-down routes in both .package mods to remove the ring when a Sim is aged below Teen, and re-add it if a younger Sim who still has the marriage flag is aged back up. No more rings for children or younger. (This was only an issue for wedding/engagement rings, not other accessories.)
- Error when another Sim tries to interact with the baby.
  * Claude's explanation: 🤖 *A Sim's *allowed height flags* (object `Data[4]`) are set once, when the Sim is created, by `Function - Init Person`. Babies and toddlers get one extra bit. Nothing updates the flags on an age change, so a Sim aged down keeps the adult value, and no carry slot accepts it: the `Snap Into` in `Interaction - Pickup - Be Picked Up` fails, and the pickup hits a Break Point. The fix is in the data, not the .asi. Both `set-age-baby.package` and the patched Blender re-run Init Person's height rule from the destination age on every age change. That sets the bit going down to Baby and clears it again going back up.*
- Aging a Sim down and then back up to the age they started from resulted in a blue flashing face. 
  * Claude's explanation: 🤖 *During the face re-bake, the speculative loader can hold the old age's SHPE/CRES records open. The write is then refused, and the Sim's face turns blue when it later grows back into that age. The patch routes the Age primitive's one call (`a028fd26`) through `age_wrap`. It also replaces `cTSPersistSpeculativeLoader` vftable slot 5 (RequestPreload) with `req_hook`, which drops keep-open preloads while that frame is live.*

  Apparently this is something that could happen aging Sims up and down in other situations as well, not just with this mod, so this mod may technically also act as a bug fix if you've ever had this issue elsewhere. If you do have a flashing-blue-faced Sim, tools/staleshape.py in the repo can be used to fix it.
