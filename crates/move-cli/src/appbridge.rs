use std::collections::{BTreeMap, BTreeSet};

use regex::{Regex, RegexSet};
use serde::{Deserialize, Serialize};

const CATALOG: &str = include_str!("../../../apps/appbridge-catalog.json");
const LIBRARY: &str = include_str!("../../../apps/appbridge-library.tsv");
#[cfg(target_os = "linux")]
const FLATPAK_PREFIX: &str = "flatpak:";

#[derive(Clone, Deserialize, Serialize)]
pub struct Recommendation {
    name: String,
    package: String,
    #[serde(rename = "match")]
    match_kind: String,
    details: Option<String>,
}

#[derive(Deserialize)]
struct Rule {
    pattern: Option<String>,
    #[serde(default)]
    aliases: Vec<String>,
    #[serde(flatten)]
    recommendation: Recommendation,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RegisteredApp {
    name: String,
    scope: String,
}

#[derive(Serialize)]
pub struct InventoryRow {
    windows_name: String,
    name: String,
    package: Option<String>,
    #[serde(rename = "match")]
    match_kind: String,
    details: Option<String>,
}

fn rules() -> Vec<Rule> {
    serde_json::from_str(CATALOG).expect("AppBridge catalog JSON is invalid")
}

fn library() -> impl Iterator<Item = (&'static str, &'static str, &'static str)> {
    LIBRARY.lines().filter_map(|line| {
        let (package, rest) = line.split_once('\t')?;
        let (name, action) = rest.split_once('\t')?;
        Some((package, name, action))
    })
}

pub fn inventory(mut applications: Vec<RegisteredApp>) -> Vec<InventoryRow> {
    // Exact names (including Store identities) take priority over older patterns.
    // Compile the version patterns once for the whole inventory.
    let rules = rules();
    let mut aliases = BTreeMap::new();
    let mut patterns = Vec::new();
    let mut fallback = Vec::new();
    let candidates: BTreeMap<_, _> = library()
        .filter(|(_, _, action)| *action == "review")
        .map(|(package, name, _)| {
            (
                name.to_lowercase(),
                Recommendation {
                    name: name.into(),
                    package: package.into(),
                    match_kind: "candidate".into(),
                    details: Some(
                        "Same product name in WinGet and Linux. Check before choosing.".into(),
                    ),
                },
            )
        })
        .collect();
    for rule in &rules {
        for alias in &rule.aliases {
            aliases.insert(alias.as_str(), &rule.recommendation);
        }
        if let Some(pattern) = &rule.pattern {
            patterns.push(format!(r"\A(?:{pattern})\z"));
            fallback.push(&rule.recommendation);
        }
    }
    let patterns = RegexSet::new(patterns).expect("Invalid AppBridge catalog pattern");
    let suffix = Regex::new(concat!(
        r" (?:(?:version |v|build )?[0-9]+(?:\.[0-9]+){0,6}(?:[-+][0-9]+)?",
        r"|\((?:x64|x86|32-bit|64-bit|x64 edition|x86 edition|64-bit x64|x64 [a-z-]+|x86 [a-z-]+)\)",
        r"|(?:32|64)[ -]bit|x64|x86|- [a-z]{2}-[a-z]{2})\z"
    )).unwrap();
    for app in &mut applications {
        app.name = app.name.split_whitespace().collect::<Vec<_>>().join(" ");
    }
    applications.retain(|app| {
        !app.name.is_empty()
            && app.name.chars().count() <= 256
            && !app.name.chars().any(|c| {
                c.is_control() || matches!(c, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
            })
    });
    // A user/uninstall record is more specific than an opaque Store identity.
    // Do not let a duplicate Store row hide an ordinary registered program.
    applications.sort_by_cached_key(|app| {
        (
            app.name.to_lowercase(),
            app.scope == "store_registration",
            app.scope.clone(),
            app.name.clone(),
        )
    });
    let mut rows = BTreeMap::new();
    for app in applications {
        let folded = app.name.to_lowercase();
        rows.entry(folded.clone()).or_insert_with(|| {
            let store = app.scope == "store_registration";
            let mut normalized = folded.as_str();
            let mut recommendation = aliases.get(normalized).copied();
            if !store {
                for _ in 0..4 {
                    if recommendation.is_some() {
                        break;
                    }
                    let Some(last) = suffix.find(normalized) else {
                        break;
                    };
                    normalized = &normalized[..last.start()];
                    recommendation = aliases.get(normalized).copied();
                }
                if recommendation.is_none() {
                    recommendation = [&folded[..], normalized]
                        .into_iter()
                        .find_map(|name| patterns.matches(name).iter().next().map(|i| fallback[i]));
                }
                if recommendation.is_none() {
                    recommendation = candidates
                        .get(&folded)
                        .or_else(|| candidates.get(normalized));
                }
            } else if !folded.contains('.')
                && !matches!(folded.as_str(), "msteams" | "microsoftteams")
            {
                recommendation = None;
            }
            match recommendation {
                Some(option) => InventoryRow {
                    windows_name: app.name,
                    name: option.name.clone(),
                    package: Some(option.package.clone()),
                    match_kind: option.match_kind.clone(),
                    details: option.details.clone(),
                },
                None => InventoryRow {
                    windows_name: app.name.clone(),
                    name: app.name,
                    package: None,
                    match_kind: "unavailable".into(),
                    details: store.then(|| "Microsoft Store registration".into()),
                },
            }
        });
    }
    let mut rows: Vec<_> = rows.into_values().collect();
    rows.sort_by_key(|row| row.package.is_none());
    rows.truncate(2048);
    rows
}

pub fn selected_packages(packages: Vec<String>) -> Result<BTreeSet<String>, &'static str> {
    let allowed: BTreeSet<_> = rules()
        .into_iter()
        .map(|rule| rule.recommendation.package)
        .chain(library().map(|(package, _, _)| package.to_owned()))
        .collect();
    if packages.is_empty()
        || packages.len() > 2048
        || packages.iter().any(|id| !allowed.contains(id))
    {
        return Err("Choose packages from the reviewed AppBridge catalog.");
    }
    Ok(packages.into_iter().collect())
}

#[cfg(target_os = "linux")]
mod provision {
    use super::*;
    use std::process::{Command, Stdio};

    fn command(program: &str) -> Command {
        let mut cmd = Command::new(program);
        cmd.env_clear()
            .env("PATH", "/usr/sbin:/usr/bin")
            .env("LC_ALL", "C.UTF-8")
            .env("DEBIAN_FRONTEND", "noninteractive")
            .stdin(Stdio::null());
        // SAFETY: geteuid has no inputs. Flatpak checks HOME even for system queries.
        if unsafe { libc::geteuid() } == 0 {
            cmd.env("HOME", "/root");
        }
        cmd
    }

    fn run(program: &str, args: &[&str], events: bool) -> bool {
        let mut cmd = command(program);
        if events {
            cmd.stdout(Stdio::null());
        }
        cmd.args(args).status().is_ok_and(|status| status.success())
    }

    pub fn installed(packages: &BTreeSet<String>) -> Result<BTreeSet<String>, &'static str> {
        let mut found = BTreeSet::new();
        if packages.iter().any(|id| !id.starts_with(FLATPAK_PREFIX)) {
            let query = command("/usr/bin/dpkg-query")
                .args(["-W", "-f=${Package}\\t${db:Status-Status}\\n"])
                .output()
                .map_err(|_| "Could not read the Debian package list.")?;
            if !query.status.success() {
                return Err("Could not read the Debian package list.");
            }
            for line in String::from_utf8_lossy(&query.stdout).lines() {
                if let Some((id, "installed")) = line.split_once('\t') {
                    if packages.contains(id) {
                        found.insert(id.to_owned());
                    }
                }
            }
        }
        if packages.iter().any(|id| id.starts_with(FLATPAK_PREFIX)) {
            let query = command("/usr/bin/flatpak")
                .args(["list", "--system", "--app", "--columns=application"])
                .output()
                .map_err(|_| "Could not read the Flatpak app list.")?;
            if !query.status.success() {
                return Err("Could not read the Flatpak app list.");
            }
            for line in String::from_utf8_lossy(&query.stdout).lines() {
                let key = format!("{FLATPAK_PREFIX}{}", line.trim());
                if packages.contains(&key) {
                    found.insert(key);
                }
            }
        }
        Ok(found)
    }

    fn event(events: bool, ids: &[&str], state: &str) {
        if events {
            println!("{}", serde_json::json!({"packages": ids, "state": state}));
        }
    }

    fn apt_install(ids: &[&str], events: bool) -> bool {
        let mut args = vec![
            "-o",
            "DPkg::Lock::Timeout=90",
            "--no-remove",
            "--assume-yes",
            "install",
            "--",
        ];
        args.extend_from_slice(ids);
        if ids.contains(&"steam-installer") {
            args.push("steam-libs-i386:i386");
        }
        run("/usr/bin/apt-get", &args, events)
    }

    fn install_group(ids: &[&str], events: bool) -> bool {
        event(events, ids, "installing");
        if apt_install(ids, events) {
            event(events, ids, "installed");
            return true;
        }
        if ids.len() == 1 {
            event(events, ids, "failed");
            return false;
        }
        // Keep one unavailable package from blocking the rest of the approved list.
        let (left, right) = ids.split_at(ids.len() / 2);
        let first = install_group(left, events);
        install_group(right, events) && first
    }

    pub fn install(packages: BTreeSet<String>, events: bool) -> bool {
        // SAFETY: geteuid has no inputs and returns the effective user ID.
        if unsafe { libc::geteuid() } != 0 {
            eprintln!("AppBridge package installation needs administrator permission.");
            return false;
        }
        let release = std::fs::read_to_string("/etc/os-release").unwrap_or_default();
        if !["ID=debian", "VERSION_CODENAME=trixie"]
            .iter()
            .all(|required| release.lines().any(|line| line == *required))
        {
            eprintln!("AppBridge package installation requires Debian 13.");
            return false;
        }
        let (flatpaks, mut debs): (Vec<_>, Vec<_>) = packages
            .iter()
            .map(String::as_str)
            .partition(|id| id.starts_with(FLATPAK_PREFIX));
        let mut success = true;
        if !debs.is_empty() {
            if debs.contains(&"steam-installer")
                && !(cfg!(target_arch = "x86_64")
                    && run("/usr/bin/dpkg", &["--add-architecture", "i386"], events))
            {
                event(events, &["steam-installer"], "failed");
                debs.retain(|id| *id != "steam-installer");
                success = false;
            }
            event(events, &debs, "checking");
            let updated = run(
                "/usr/bin/apt-get",
                &[
                    "-o",
                    "Acquire::Retries=1",
                    "-o",
                    "Acquire::http::Timeout=20",
                    "-o",
                    "APT::Update::Error-Mode=any",
                    "update",
                ],
                events,
            );
            if updated {
                for group in debs.chunks(12) {
                    success &= install_group(group, events);
                }
            } else {
                event(events, &debs, "waiting");
                success = false;
            }
        }
        if !flatpaks.is_empty() {
            event(events, &flatpaks, "checking");
            let available = run(
                "/usr/bin/flatpak",
                &[
                    "remote-add",
                    "--system",
                    "--if-not-exists",
                    "flathub",
                    "https://dl.flathub.org/repo/flathub.flatpakrepo",
                ],
                events,
            );
            // Read the remote summary once. A configured remote can also be offline.
            if !available
                || !run(
                    "/usr/bin/flatpak",
                    &[
                        "remote-ls",
                        "--system",
                        "--app",
                        "--columns=application",
                        "flathub",
                    ],
                    true,
                )
            {
                event(events, &flatpaks, "waiting");
                return false;
            }
            let mut consecutive_failures = 0;
            for (index, &package) in flatpaks.iter().enumerate() {
                if consecutive_failures == 3 {
                    event(events, &flatpaks[index..], "waiting");
                    return false;
                }
                let id = package
                    .strip_prefix(FLATPAK_PREFIX)
                    .expect("Flatpak prefix");
                event(events, &[package], "installing");
                let done = run(
                    "/usr/bin/flatpak",
                    &[
                        "install",
                        "--system",
                        "--noninteractive",
                        "--assumeyes",
                        "--app",
                        "flathub",
                        id,
                    ],
                    events,
                );
                consecutive_failures = if done { 0 } else { consecutive_failures + 1 };
                event(
                    events,
                    &[package],
                    if done { "installed" } else { "failed" },
                );
                success &= done;
            }
        }
        success
    }
}

#[cfg(target_os = "linux")]
pub use provision::{install, installed};

#[cfg(not(target_os = "linux"))]
pub fn install(_packages: BTreeSet<String>, _events: bool) -> bool {
    eprintln!("AppBridge installs packages on Debian.");
    false
}
