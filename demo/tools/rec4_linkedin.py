"""Clip 4: the real LinkedIn DM. Opens Chrome on this computer (log in once - not recorded),
then a recorded window: the agent opens TEST_LINKEDIN_URL, types the drafted DM, YOU click Send."""
import os, shutil, sys, glob
from pathlib import Path
os.chdir("C:/Users/Salim/Downloads/Human_Archive_BD_Agent"); sys.path.insert(0, os.getcwd())
rec = Path("C:/Users/Salim/Downloads/Human_Archive_BD_Agent/demo/parts/_rec4"); shutil.rmtree(rec, ignore_errors=True); rec.mkdir(parents=True)
os.environ["LI_RECORD_DIR"] = str(rec)
from ha_agent import config, linkedin
key, cfg = config.resolve_industry("Repair and Servicing"); path = config.run_dir(key, "Delhi NCR")
target, status = linkedin.send_dm(path, sys.argv[1], live=False)
print("DM status:", status)
vids = sorted(glob.glob(str(rec / "*.webm")), key=os.path.getmtime)
if vids:
    shutil.move(vids[-1], rec.parent / "4_linkedin.webm"); print("video saved")
shutil.rmtree(rec, ignore_errors=True)
