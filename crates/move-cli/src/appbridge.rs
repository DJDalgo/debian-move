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
    use crate::package_health::{Problem, audit_problem};
    use std::io::{BufRead, BufReader};
    use std::path::Path;
    use std::process::{Child, Command, ExitStatus, Stdio};
    use std::thread;
    use std::time::{Duration, Instant};

    const APT_OPTIONS: [&str; 14] = [
        "-o",
        "Dir::Cache::pkgcache=",
        "-o",
        "Dir::Cache::srcpkgcache=",
        "-o",
        "DPkg::Lock::Timeout=90",
        "-o",
        "Acquire::Retries=1",
        "-o",
        "Acquire::http::Timeout=20",
        "-o",
        "Acquire::https::Timeout=20",
        "-o",
        "Dpkg::Use-Pty=0",
    ];
    const APT: &str = "/usr/bin/apt-get";
    const FLATPAK: &str = "/usr/bin/flatpak";

    fn stopping() -> bool {
        Path::new("/run/debian-move-appbridge/stopping").exists()
    }

    fn download_only(program: &str, args: &[&str]) -> bool {
        match program {
            APT => {
                !args.contains(&"--no-download")
                    && (args.last() == Some(&"update") && !args.contains(&"install")
                        || args.contains(&"--download-only"))
            }
            FLATPAK => args.first() == Some(&"remote-ls") || args.contains(&"--no-deploy"),
            _ => false,
        }
    }

    // Let an active package configuration finish. A download can be paused
    // independently without signalling dpkg, its scripts or a deployment.
    fn wait_for_tool(
        child: &mut Child,
        can_pause: bool,
        requested: impl Fn() -> bool,
    ) -> std::io::Result<(ExitStatus, bool)> {
        if can_pause {
            loop {
                if let Some(status) = child.try_wait()? {
                    return Ok((status, false));
                }
                if requested() {
                    // SAFETY: this is our own unreaped download child. Its PID
                    // cannot be reused until we wait for it below.
                    unsafe { libc::kill(child.id() as libc::pid_t, libc::SIGINT) };
                    return child.wait().map(|status| (status, true));
                }
                thread::sleep(Duration::from_millis(150));
            }
        }
        child.wait().map(|status| (status, false))
    }

    fn emit(enabled: bool, ids: &[&str], state: &str, problem: Option<&Problem>) {
        if enabled {
            println!(
                "{}",
                serde_json::json!({"packages": ids, "state": state, "problem": problem})
            );
        } else if let Some(reason) = problem {
            eprintln!(
                "AppBridge {} failed ({} / {}).",
                reason.stage, reason.code, reason.exit
            );
        }
    }

    fn failed(enabled: bool, ids: &[&str], problem: &Problem) {
        emit(
            enabled,
            ids,
            if problem.transient() {
                "waiting"
            } else {
                "failed"
            },
            Some(problem),
        );
    }

    // Drain both streams. Retain only a bounded tail in memory. Persist categories,
    // never maintainer script output, package URLs, terminal escapes or profile paths.
    fn tail(stream: impl std::io::Read, ids: &[&str], progress: bool) -> String {
        let mut reader = BufReader::new(stream);
        let mut bytes = Vec::new();
        let mut line = Vec::new();
        let mut configuring = false;
        loop {
            line.clear();
            match std::io::Read::take(&mut reader, 16384).read_until(b'\n', &mut line) {
                Ok(0) | Err(_) => break,
                Ok(_) => {}
            }
            if progress
                && !configuring
                && (line.starts_with(b"Setting up ") || line.starts_with(b"Unpacking "))
            {
                configuring = true;
                emit(true, ids, "configuring", None);
            }
            if bytes.len() + line.len() > 65536 {
                bytes.drain(..32768);
            }
            bytes.extend_from_slice(&line);
        }
        String::from_utf8_lossy(&bytes).into_owned()
    }

    fn execute(
        program: &str,
        args: &[&str],
        stage: &'static str,
        ids: &[&str],
        events: bool,
    ) -> Result<(), Problem> {
        if stopping() {
            return Err(Problem::new("shutdown", stage, -1));
        }
        let tool = || Problem::new("tool", stage, -1);
        let mut child = command(program)
            .args(args)
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .map_err(|_| tool())?;
        let err_pipe = child.stderr.take().ok_or_else(tool)?;
        let errors = thread::spawn(move || tail(err_pipe, &[], false));
        let stdout = child.stdout.take().ok_or_else(tool)?;
        let (out, (status, paused)) = thread::scope(|scope| {
            let output =
                scope.spawn(|| tail(stdout, ids, events && program == APT && stage == "install"));
            let result = wait_for_tool(&mut child, download_only(program, args), stopping);
            Ok::<_, Problem>((
                output.join().map_err(|_| tool())?,
                result.map_err(|_| tool())?,
            ))
        })?;
        let err = errors.join().map_err(|_| tool())?;
        if paused {
            Err(Problem::new("shutdown", stage, status.code().unwrap_or(-1)))
        } else if status.success() {
            Ok(())
        } else {
            Err(Problem::from_output(
                stage,
                status.code().unwrap_or(-1),
                &format!("{err}\n{out}"),
            ))
        }
    }

    fn audit() -> Result<(), Problem> {
        let database = || Problem::new("database", "audit", -1);
        let audit = command("/usr/bin/dpkg")
            .arg("--audit")
            .output()
            .map_err(|_| database())?;
        let query = command("/usr/bin/dpkg-query")
            .args([
                "-W",
                "-f=${Package}\\t${db:Status-Status}\\t${db:Status-Eflag}\\n",
            ])
            .output()
            .map_err(|_| database())?;
        for output in [&audit, &query] {
            if !output.status.success() {
                return Err(Problem::from_output(
                    "audit",
                    output.status.code().unwrap_or(-1),
                    &String::from_utf8_lossy(&output.stderr),
                ));
            }
        }
        if let Some(problem) = audit_problem(
            &String::from_utf8_lossy(&query.stdout),
            &String::from_utf8_lossy(&audit.stdout),
        ) {
            return Err(problem);
        }
        Ok(())
    }

    fn apt_update(events: bool, ids: &[&str]) -> Result<(), Problem> {
        let mut args = APT_OPTIONS.to_vec();
        args.extend(["-o", "APT::Update::Error-Mode=any", "update"]);
        let start = Instant::now();
        loop {
            match execute(APT, &args, "refresh", ids, events) {
                Err(p) if p.code == "busy" && start.elapsed() < Duration::from_secs(90) => {
                    emit(events, ids, "waiting", Some(&p));
                    thread::sleep(Duration::from_secs(3));
                }
                result => return result,
            }
        }
    }

    fn install_group(ids: &[&str], events: bool) -> Result<bool, Problem> {
        audit()?;
        let mut args = APT_OPTIONS.to_vec();
        let mode = args.len();
        args.extend([
            "--download-only",
            "--no-remove",
            "--assume-yes",
            "install",
            "--",
        ]);
        args.extend_from_slice(ids);
        if ids.contains(&"steam-installer") {
            args.push("steam-libs-i386:i386");
        }
        emit(events, ids, "downloading", None);
        let result = execute(APT, &args, "download", ids, events).and_then(|_| {
            audit()?;
            args[mode] = "--no-download";
            emit(events, ids, "installing", None);
            execute(APT, &args, "install", ids, events)
        });
        match result {
            Ok(()) => {
                audit()?;
                emit(events, ids, "installed", None);
                Ok(true)
            }
            // Only split a known package-selection error. Never retry a failed script.
            Err(p) if matches!(p.code, "unavailable" | "removal") => {
                if ids.len() == 1 {
                    failed(events, ids, &p);
                    return Ok(false);
                }
                let (left, right) = ids.split_at(ids.len() / 2);
                let first = install_group(left, events)?;
                Ok(install_group(right, events)? && first)
            }
            Err(p) => Err(p),
        }
    }

    fn debian(mut ids: Vec<&str>, events: bool) -> bool {
        if ids.is_empty() {
            return true;
        }
        emit(events, &ids, "checking", None);
        if let Err(p) = audit() {
            failed(events, &ids, &p);
            return false;
        }
        let mut success = true;
        if ids.contains(&"steam-installer") {
            let result = if cfg!(target_arch = "x86_64") {
                execute(
                    "/usr/bin/dpkg",
                    &["--add-architecture", "i386"],
                    "architecture",
                    &[],
                    false,
                )
            } else {
                Err(Problem::new("architecture", "architecture", -1))
            };
            if let Err(p) = result {
                failed(events, &["steam-installer"], &p);
                ids.retain(|id| *id != "steam-installer");
                if ids.is_empty() {
                    return false;
                }
                success = false;
            }
        }
        if let Err(p) = apt_update(events, &ids) {
            failed(events, &ids, &p);
            return false;
        }
        let mut check = APT_OPTIONS.to_vec();
        check.push("check");
        if let Err(p) = execute(APT, &check, "dependencies", &ids, events) {
            failed(events, &ids, &p);
            return false;
        }
        for (index, group) in ids.chunks(6).enumerate() {
            match install_group(group, events) {
                Ok(ok) => success &= ok,
                Err(p) => {
                    failed(events, &ids[index * 6..], &p);
                    return false;
                }
            }
        }
        success
    }

    fn flathub_remote() -> Result<(), Problem> {
        execute(
            FLATPAK,
            &[
                "remote-add",
                "--system",
                "--if-not-exists",
                "flathub",
                "https://dl.flathub.org/repo/flathub.flatpakrepo",
            ],
            "remote",
            &[],
            false,
        )?;
        let remotes = command(FLATPAK)
            .args(["remotes", "--system", "--columns=name,url,options"])
            .output()
            .map_err(|_| Problem::new("tool", "remote", -1))?;
        let valid = String::from_utf8_lossy(&remotes.stdout)
            .lines()
            .any(|line| {
                let mut columns = line.split_whitespace();
                columns.next() == Some("flathub")
                    && matches!(
                        columns.next(),
                        Some(
                            "https://dl.flathub.org/repo/"
                                | "https://dl.flathub.org/repo"
                                | "https://flathub.org/repo/"
                        )
                    )
                    && !line.contains("no-gpg-verify")
                    && !line.contains("disabled")
            });
        if !remotes.status.success() || !valid {
            return Err(Problem::new("trust", "remote", -1));
        }
        execute(
            FLATPAK,
            &[
                "remote-ls",
                "--system",
                "--app",
                "--columns=application",
                "flathub",
            ],
            "refresh",
            &[],
            false,
        )
    }

    fn flathub(ids: &[&str], events: bool) -> bool {
        if ids.is_empty() {
            return true;
        }
        emit(events, ids, "checking", None);
        if let Err(p) = flathub_remote() {
            failed(events, ids, &p);
            return false;
        }
        let mut success = true;
        for (index, &package) in ids.iter().enumerate() {
            let id = package
                .strip_prefix(FLATPAK_PREFIX)
                .expect("Flatpak prefix");
            emit(events, &[package], "downloading", None);
            let install = |mode: &str, stage: &'static str| {
                execute(
                    FLATPAK,
                    &[
                        "install",
                        "--system",
                        "--noninteractive",
                        "--assumeyes",
                        mode,
                        "--app",
                        "flathub",
                        id,
                    ],
                    stage,
                    &[package],
                    events,
                )
            };
            let result = install("--no-deploy", "download").and_then(|_| {
                emit(events, &[package], "installing", None);
                install("--no-pull", "install")
            });
            match result {
                Ok(()) => emit(events, &[package], "installed", None),
                Err(p) if p.transient() || p.code == "space" || p.code == "trust" => {
                    failed(events, &ids[index..], &p);
                    return false;
                }
                Err(p) => {
                    failed(events, &[package], &p);
                    success = false;
                }
            }
        }
        success
    }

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

    pub fn installed(packages: &BTreeSet<String>) -> Result<BTreeSet<String>, &'static str> {
        let mut found = BTreeSet::new();
        if packages.iter().any(|id| !id.starts_with(FLATPAK_PREFIX)) {
            let query = command("/usr/bin/dpkg-query")
                .args([
                    "-W",
                    "-f=${Package}\\t${db:Status-Status}\\t${db:Status-Eflag}\\t${Architecture}\\n",
                ])
                .output()
                .map_err(|_| "Could not read the Debian package list.")?;
            if !query.status.success() {
                return Err("Could not read the Debian package list.");
            }
            let mut steam_i386 = false;
            for line in String::from_utf8_lossy(&query.stdout).lines() {
                let mut fields = line.split('\t');
                if let (Some(id), Some("installed"), Some("ok"), Some(arch)) =
                    (fields.next(), fields.next(), fields.next(), fields.next())
                {
                    steam_i386 |= id == "steam-libs-i386" && arch == "i386";
                    if packages.contains(id) && matches!(arch, "all" | "amd64") {
                        found.insert(id.to_owned());
                    }
                }
            }
            if !steam_i386 {
                found.remove("steam-installer");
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
        let (flatpaks, debs): (Vec<_>, Vec<_>) = packages
            .iter()
            .map(String::as_str)
            .partition(|id| id.starts_with(FLATPAK_PREFIX));
        // One ordered queue per source. A busy Debian transaction cannot starve
        // Flathub. println! serializes events and the parent checkpoints them.
        thread::scope(|scope| {
            let debian_worker = scope.spawn(|| debian(debs, events));
            let flatpak_ok = flathub(&flatpaks, events);
            debian_worker.join().unwrap_or(false) && flatpak_ok
        })
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        #[test]
        fn shutdown_pauses_fetches_but_never_interrupts_installation() {
            assert!(download_only(APT, &["-o", "Acquire::Retries=1", "update"]));
            assert!(download_only(
                APT,
                &["--download-only", "install", "--", "7zip"]
            ));
            assert!(download_only(FLATPAK, &["install", "--no-deploy", "--app"]));
            assert!(!download_only(FLATPAK, &["install", "--no-pull", "--app"]));
            assert!(!download_only(
                APT,
                &["--no-download", "install", "--", "update"]
            ));
            assert!(!download_only(APT, &["install", "--", "update"]));
            assert!(!download_only("/usr/bin/dpkg", &["--configure", "-a"]));
            let mut fetch = command("/usr/bin/sleep").arg("4").spawn().unwrap();
            let (status, paused) = wait_for_tool(&mut fetch, true, || true).unwrap();
            assert!(paused && !status.success());
            let mut commit = command("/usr/bin/true").spawn().unwrap();
            let (status, paused) = wait_for_tool(&mut commit, false, || true).unwrap();
            assert!(!paused && status.success());
        }
    }
}

#[cfg(target_os = "linux")]
pub use provision::{install, installed};

#[cfg(not(target_os = "linux"))]
pub fn install(_packages: BTreeSet<String>, _events: bool) -> bool {
    eprintln!("AppBridge installs packages on Debian.");
    false
}
