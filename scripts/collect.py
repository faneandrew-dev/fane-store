"""Fane Store collector.

Looks through all of Andrew's GitHub repos for a release called "store-build"
(made by each app's own build). If it holds a newer version than the store has,
the APK is copied into this repo's releases and apps.json is updated.
"""
import datetime, hashlib, json, os, re, subprocess, sys, tempfile

OWNER = "faneandrew-dev"
STORE = OWNER + "/fane-store"
TAG = "store-build"


def gh(*args, check=True, write=False):
    env = dict(os.environ)
    if write:  # releases in this repo are written with the workflow's own token
        env["GH_TOKEN"] = os.environ["STORE_WRITE_TOKEN"]
    return subprocess.run(["gh", *args], check=check, capture_output=True, text=True, env=env)


repos = json.loads(gh("repo", "list", OWNER, "--limit", "200", "--json", "name").stdout)
names = sorted(r["name"] for r in repos if r["name"] != "fane-store")
print("Looking at", len(names), "repos")

apps = json.load(open("apps.json"))
by_id = {a["id"]: a for a in apps}
changed = []

for name in names:
    repo = OWNER + "/" + name
    view = gh("release", "view", TAG, "-R", repo, "--json", "assets", check=False)
    if view.returncode != 0:
        continue
    tmp = tempfile.mkdtemp()
    got = gh("release", "download", TAG, "-R", repo, "-p", "store-meta.json", "-D", tmp, "--clobber", check=False)
    if got.returncode != 0:
        print(name, ": no store-meta.json, skipping")
        continue
    meta = json.load(open(tmp + "/store-meta.json"))
    app_id = str(meta.get("id", ""))
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", app_id):
        print(name, ": bad id, skipping")
        continue
    have = by_id.get(app_id)
    if have and have.get("package") != meta["package"]:
        print(name, ": id", app_id, "already belongs to another package, skipping")
        continue
    if have and int(have["versionCode"]) >= int(meta["versionCode"]):
        continue

    gh("release", "download", TAG, "-R", repo, "-p", app_id + ".apk", "-D", tmp, "--clobber")
    apk = tmp + "/" + app_id + ".apk"
    digest = hashlib.sha256(open(apk, "rb").read()).hexdigest()
    if meta.get("sha256") and meta["sha256"] != digest:
        print(name, ": APK checksum does not match, skipping")
        continue

    icon_url = have.get("icon", "") if have else ""
    ig = gh("release", "download", TAG, "-R", repo, "-p", "icon.png", "-D", tmp, "--clobber", check=False)
    if ig.returncode == 0 and os.path.exists(tmp + "/icon.png"):
        os.makedirs("icons", exist_ok=True)
        subprocess.run(["cp", tmp + "/icon.png", "icons/" + app_id + ".png"], check=True)
        icon_url = ("https://raw.githubusercontent.com/" + STORE + "/main/icons/" + app_id
                    + ".png?v=" + str(meta["versionCode"]))

    if gh("release", "view", app_id, "-R", STORE, check=False, write=True).returncode != 0:
        gh("release", "create", app_id, "-R", STORE, "--title", meta["name"],
           "--notes", "Latest " + meta["name"] + " build", write=True)
    gh("release", "upload", app_id, apk, "-R", STORE, "--clobber", write=True)

    entry = {
        "icon": icon_url,
        "id": app_id,
        "name": meta["name"],
        "package": meta["package"],
        "versionCode": int(meta["versionCode"]),
        "versionName": meta["versionName"],
        "size": os.path.getsize(apk),
        "date": datetime.date.today().strftime("%d/%m/%Y"),
        "url": "https://github.com/" + STORE + "/releases/download/" + app_id + "/" + app_id + ".apk",
        "desc": meta.get("desc", ""),
        "color": meta.get("color", "#2f7bd0"),
        "letter": meta.get("letter", meta["name"][:1].upper()),
        "changelog": meta.get("changelog", []),
    }
    apps = [a for a in apps if a.get("id") != app_id] + [entry]
    by_id[app_id] = entry
    changed.append(meta["name"] + " " + meta["versionName"])
    print("Added", meta["name"], meta["versionName"])

if changed:
    apps.sort(key=lambda a: a["name"].lower())
    with open("apps.json", "w") as f:
        json.dump(apps, f, indent=2)
        f.write("\n")
    open("/tmp/commit-message.txt", "w").write(", ".join(changed))
else:
    print("Nothing new")
