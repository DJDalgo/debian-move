//! Classify package tool output without forwarding terminal output, URLs or user data.
use regex::Regex;
use serde::Serialize;

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub(crate) struct Problem {
    pub code: &'static str,
    pub stage: &'static str,
    pub exit: i32,
    pub package: Option<String>,
}

impl Problem {
    pub fn new(code: &'static str, stage: &'static str, exit: i32) -> Self {
        Self {
            code,
            stage,
            exit,
            package: None,
        }
    }

    pub fn transient(&self) -> bool {
        matches!(self.code, "busy" | "network" | "shutdown" | "repository")
    }

    pub fn from_output(stage: &'static str, exit: i32, text: &str) -> Self {
        let low = text.to_ascii_lowercase();
        let any = |patterns: &[&str]| patterns.iter().any(|term| low.contains(term));
        let code = if any(&[
            "could not get lock",
            "unable to acquire the dpkg frontend lock",
            "lock was locked",
            "is locked by",
            "unable to lock directory",
            "resource temporarily unavailable",
        ]) {
            "busy"
        } else if any(&[
            "no space left",
            "not enough free space",
            "insufficient disk space",
        ]) {
            "space"
        } else if any(&["dpkg was interrupted", "dpkg --configure -a"]) {
            "configure"
        } else if any(&[
            "captive portal",
            "clearsigned file isn't valid",
            "network authentication required",
            "does the network require authentication",
            "unexpectedly redirected",
            "could not connect to",
        ]) {
            "network"
        } else if any(&[
            "not signed",
            "invalid signature",
            "no_pubkey",
            "certificate verification",
            "signature verification",
            "gpg error",
            "not valid yet",
            "unauthenticated packages",
        ]) {
            "trust"
        } else if any(&[
            "temporary failure resolving",
            "could not resolve",
            "network is unreachable",
            "failed to connect",
            "could not connect",
            "timed out",
            "timeout was reached",
            "connection reset",
            "connection refused",
            "couldn’t connect",
            "cannot resolve host",
        ]) {
            "network"
        } else if any(&[
            "dependency problems",
            "unmet dependencies",
            "fix-broken",
            "broken packages",
        ]) {
            "dependencies"
        } else if any(&[
            "post-installation script",
            "pre-installation script",
            "dpkg: error processing package",
            "dpkg returned an error",
            "sub-process /usr/bin/dpkg",
        ]) {
            "script"
        } else if any(&[
            "unable to locate package",
            "no installation candidate",
            "has no installation candidate",
            "nothing matches",
            "no remote refs found",
            "has been obsoleted",
        ]) {
            "unavailable"
        } else if any(&["removals are not allowed", "packages need to be removed"]) {
            "removal"
        } else if stage == "refresh"
            || any(&["failed to fetch", "unable to fetch", "failed to download"])
        {
            "repository"
        } else {
            "tool"
        };
        let mut result = Self::new(code, stage, exit);
        let package = Regex::new(r"(?m)^(?:dpkg: error processing package |E: Unable to locate package |E: Package ')([a-z0-9][a-z0-9+.-]{0,100})(?:[: ']|$)").unwrap();
        result.package = package.captures(text).map(|c| c[1].to_owned());
        result
    }
}

pub(crate) fn audit_problem(query: &str, audit: &str) -> Option<Problem> {
    let mut pending = None;
    for line in query.lines() {
        let mut fields = line.split('\t');
        let (Some(name), Some(status), Some(error), None) =
            (fields.next(), fields.next(), fields.next(), fields.next())
        else {
            return Some(Problem::new("database", "audit", -1));
        };
        if error != "ok"
            || !matches!(
                status,
                "installed"
                    | "not-installed"
                    | "config-files"
                    | "unpacked"
                    | "half-configured"
                    | "triggers-awaited"
                    | "triggers-pending"
            )
        {
            return Some(Problem::new("database", "audit", 0));
        }
        if matches!(
            status,
            "unpacked" | "half-configured" | "triggers-awaited" | "triggers-pending"
        ) && pending.is_none()
        {
            let mut problem = Problem::new("configure", "audit", 0);
            if name.len() <= 100
                && name
                    .chars()
                    .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || "+.-".contains(c))
            {
                problem.package = Some(name.into());
            }
            pending = Some(problem);
        }
    }
    if query.trim().is_empty() || (pending.is_none() && !audit.trim().is_empty()) {
        return Some(Problem::new("database", "audit", 0));
    }
    pending
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn distinguishes_pending_configuration_from_database_damage() {
        assert_eq!(audit_problem("vlc\tinstalled\tok\n", ""), None);
        let pending = audit_problem("vlc\tunpacked\tok\n", "pending").unwrap();
        assert_eq!(pending.code, "configure");
        assert_eq!(pending.package.as_deref(), Some("vlc"));
        for query in [
            "",
            "broken",
            "vlc\thalf-installed\tok",
            "vlc\tinstalled\treinstreq",
        ] {
            assert_eq!(audit_problem(query, "").unwrap().code, "database");
        }
        assert_eq!(
            audit_problem("vlc\tinstalled\tok", "unexpected")
                .unwrap()
                .code,
            "database"
        );
    }
    #[test]
    fn categorises_errors_and_never_relays_private_output() {
        for (error, code) in [
            ("E: Could not get lock /var/lib/apt/lists/lock", "busy"),
            ("dpkg was interrupted", "configure"),
            (
                "dpkg: error processing package vlc:amd64 (--configure)",
                "script",
            ),
            (
                "Failed to fetch https://secret.invalid Temporary failure resolving",
                "network",
            ),
            ("No space left on device", "space"),
            ("Unmet dependencies", "dependencies"),
            ("E: Unable to locate package vlc", "unavailable"),
            ("Certificate verification failed", "trust"),
            ("unrecognised error", "tool"),
        ] {
            let problem = Problem::from_output("install", 100, &format!("{error}\n/home/secret"));
            assert_eq!(problem.code, code);
            assert_eq!(problem.transient(), matches!(code, "busy" | "network"));
            assert!(!serde_json::to_string(&problem).unwrap().contains("secret"));
            if code == "script" {
                assert_eq!(problem.package.as_deref(), Some("vlc"));
            }
        }
    }
}
