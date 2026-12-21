use std::fs::File;
use std::io::{self, Read, Write};
use std::path::PathBuf;
use std::process::ExitCode;

use clap::{Parser, Subcommand};
use move_core::plan::{SetupEvidence, propose};
use move_core::{BlockDevice, FindingCode, Firmware, SCAN_SCHEMA_VERSION, ScanReport, ScanSource};
use move_discovery::{ScanError, scan_fixture, scan_live};

#[cfg(target_os = "linux")]
mod app_files;
mod appbridge;
#[cfg(target_os = "linux")]
mod folders;
mod handoff;
#[cfg(any(target_os = "linux", test))]
mod package_health;
mod preferences;

const DEFAULT_FIXTURE: &[u8] = include_bytes!("../../../tests/fixtures/basic-gpt.json");
const SETUP_FIXTURE: &[u8] = include_bytes!("../../../tests/fixtures/setup-gpt.json");
const MAX_EVIDENCE_BYTES: u64 = 8 * 1024 * 1024;

#[derive(Parser)]
#[command(
    name = "debian-move",
    version,
    about = "Debian Move storage discovery and installation planning"
)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Inventory storage using a synthetic fixture unless live discovery is explicitly requested
    Scan {
        /// Query Linux kernel and udev metadata for this session
        #[arg(long, conflicts_with = "fixture")]
        live: bool,

        /// Read a version 1 synthetic lsblk fixture from a regular file
        #[arg(long, value_name = "FILE")]
        fixture: Option<PathBuf>,

        /// Print a versioned JSON diagnostic report
        #[arg(long)]
        json: bool,

        /// Include private paths and storage identifiers in JSON output
        #[arg(long, requires = "json")]
        include_identifiers: bool,
    },
    /// Propose an installation from GPT geometry and optional NTFS probe evidence
    Propose {
        /// Read setup evidence from a JSON file, or - for standard input
        #[arg(long, value_name = "FILE")]
        evidence: Option<PathBuf>,

        /// Use this many GiB for Debian
        #[arg(long, value_name = "GIB")]
        size_gib: Option<u64>,
    },
    /// Match Windows application registrations supplied as JSON on standard input
    AppbridgeInventory,
    /// Convert one supported Windows settings document to portable, filtered preferences
    AppbridgePreferences,
    /// Apply a reviewed, allowlisted package list supplied as JSON on standard input
    AppbridgeInstall {
        /// Emit machine-readable progress for the installed AppBridge dashboard
        #[arg(long)]
        events: bool,
    },
    /// Return installed packages from the requested catalog subset in one query per source
    #[cfg(target_os = "linux")]
    AppbridgeInstalled,
    /// Copy matched files between two already opened directories without following Windows links
    #[cfg(target_os = "linux")]
    AppbridgeCopy {
        #[arg(long)]
        source_fd: i32,
        #[arg(long)]
        destination_fd: i32,
    },
    /// Validate the installer approval and required backup and resize confirmations
    InstallerApproval,
    /// Validate Calamares mount input against reviewed and fresh geometry
    InstallerHandoff,
    /// List safe child directories of an already opened NTFS directory
    #[cfg(target_os = "linux")]
    FolderList {
        #[arg(long)]
        fd: i32,
    },
    /// Check an already opened NTFS directory before allowing edits
    #[cfg(target_os = "linux")]
    FolderCheckWritable {
        #[arg(long)]
        fd: i32,
    },
}

fn main() -> ExitCode {
    match Cli::parse().command {
        Command::Scan {
            live,
            fixture,
            json,
            include_identifiers,
        } => scan(live, fixture, json, include_identifiers),
        Command::Propose { evidence, size_gib } => propose_setup(evidence, size_gib),
        Command::AppbridgeInventory => json_operation(|apps| Ok(appbridge::inventory(apps))),
        Command::AppbridgePreferences => json_operation(preferences::convert),
        #[cfg(target_os = "linux")]
        Command::AppbridgeInstalled => json_operation(|packages| {
            appbridge::installed(&appbridge::selected_packages(packages)?)
        }),
        Command::AppbridgeInstall { events } => match read_json(io::stdin().lock())
            .and_then(|packages| appbridge::selected_packages(packages).ok())
        {
            Some(packages) => ExitCode::from(u8::from(!appbridge::install(packages, events))),
            None => {
                eprintln!("Choose packages from the reviewed AppBridge catalog.");
                ExitCode::from(3)
            }
        },
        #[cfg(target_os = "linux")]
        Command::AppbridgeCopy {
            source_fd,
            destination_fd,
        } => json_operation(|request| app_files::copy(source_fd, destination_fd, request)),
        Command::InstallerApproval => json_operation(handoff::approve),
        Command::InstallerHandoff => json_operation(handoff::verify),
        #[cfg(target_os = "linux")]
        Command::FolderList { fd } => json_output(folders::browse(fd)),
        #[cfg(target_os = "linux")]
        Command::FolderCheckWritable { fd } => json_output(folders::verify_writable(fd)),
    }
}

fn scan(live: bool, fixture: Option<PathBuf>, json: bool, include_identifiers: bool) -> ExitCode {
    let result = if live {
        scan_live(include_identifiers)
    } else if let Some(path) = fixture {
        std::fs::symlink_metadata(&path)
            .ok()
            .filter(|metadata| metadata.is_file())
            .and_then(|_| File::open(path).ok())
            .ok_or(ScanError::InputUnreadable)
            .and_then(|file| scan_fixture(file, include_identifiers))
    } else {
        scan_fixture(DEFAULT_FIXTURE, include_identifiers)
    };

    let mut output = io::stdout().lock();
    let status = match result {
        Ok(report) => {
            let written = if json {
                write_json(&mut output, &report)
            } else {
                write_report(&mut output, &report)
            };
            (written, ExitCode::SUCCESS)
        }
        Err(error) => {
            let exit_code = match error {
                ScanError::InvalidInput | ScanError::InputTooLarge | ScanError::InputUnreadable => {
                    3
                }
                ScanError::ProbeUnavailable
                | ScanError::ProbeFailed
                | ScanError::PlatformUnsupported => 4,
            };
            let written = if json {
                write_json(
                    &mut output,
                    &serde_json::json!({
                        "schema_version": SCAN_SCHEMA_VERSION,
                        "error": { "code": error.code(), "message": error.to_string() }
                    }),
                )
            } else {
                writeln!(io::stderr().lock(), "{error}")
            };
            (written, ExitCode::from(exit_code))
        }
    };
    match status {
        (Ok(()), code) => code,
        (Err(error), code) if error.kind() == io::ErrorKind::BrokenPipe => code,
        (Err(_), _) => {
            let _ = writeln!(
                io::stderr().lock(),
                "Could not write the diagnostic report."
            );
            ExitCode::from(5)
        }
    }
}

fn read_json<T: serde::de::DeserializeOwned>(reader: impl Read) -> Option<T> {
    let mut bytes = Vec::new();
    reader
        .take(MAX_EVIDENCE_BYTES + 1)
        .read_to_end(&mut bytes)
        .ok()?;
    if bytes.len() as u64 > MAX_EVIDENCE_BYTES {
        return None;
    }
    serde_json::from_slice(&bytes).ok()
}

fn json_operation<T: serde::de::DeserializeOwned, R: serde::Serialize>(
    operation: impl FnOnce(T) -> Result<R, &'static str>,
) -> ExitCode {
    let result = read_json(io::stdin().lock())
        .ok_or("Could not read the installer request.")
        .and_then(operation);
    json_output(result)
}

fn json_output<R: serde::Serialize>(result: Result<R, &str>) -> ExitCode {
    match result {
        Ok(report) => match write_json(&mut io::stdout().lock(), &report) {
            Ok(()) => ExitCode::SUCCESS,
            Err(_) => ExitCode::from(5),
        },
        Err(message) => {
            eprintln!("{message}");
            ExitCode::from(3)
        }
    }
}

fn propose_setup(path: Option<PathBuf>, size_gib: Option<u64>) -> ExitCode {
    let evidence = match path {
        None => read_json::<SetupEvidence>(SETUP_FIXTURE),
        Some(path) if path.as_os_str() == "-" => read_json(io::stdin().lock()),
        Some(path) => std::fs::symlink_metadata(&path)
            .ok()
            .filter(|metadata| metadata.is_file())
            .and_then(|_| File::open(path).ok())
            .and_then(read_json),
    };
    let Some(evidence) = evidence else {
        let _ = writeln!(io::stderr().lock(), "Could not read the setup evidence.");
        return ExitCode::from(3);
    };
    match write_json(&mut io::stdout().lock(), &propose(&evidence, size_gib)) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) if error.kind() == io::ErrorKind::BrokenPipe => ExitCode::SUCCESS,
        Err(_) => ExitCode::from(5),
    }
}

fn write_json(output: &mut impl Write, report: &impl serde::Serialize) -> io::Result<()> {
    serde_json::to_writer_pretty(&mut *output, report)?;
    writeln!(output)
}

fn write_report(output: &mut impl Write, report: &ScanReport) -> io::Result<()> {
    writeln!(output, "Debian Move read-only discovery")?;
    match report.source {
        ScanSource::Fixture => writeln!(output, "Source: synthetic fixture"),
        ScanSource::Live => writeln!(output, "Source: Linux kernel and udev metadata"),
    }?;
    writeln!(
        output,
        "Firmware: {}",
        match report.firmware {
            Firmware::Uefi => "UEFI observed",
            Firmware::LegacyOrUnavailable => "UEFI information unavailable",
            Firmware::Unknown => "unknown",
        }
    )?;
    write_devices(output, &report.devices, 0)?;
    for finding in &report.findings {
        let message = match finding.code {
            FindingCode::UefiNotVerified => "UEFI boot could not be verified.",
            FindingCode::NoDisksObserved => "No disk devices were observed.",
            FindingCode::NonGptDisk => "This partition table is outside the supported GPT layout.",
            FindingCode::BitlockerSignature => "A BitLocker signature was reported.",
            FindingCode::ComplexStorage => "A complex storage layout was reported.",
            FindingCode::NtfsCandidate => {
                "NTFS partition observed. Windows and filesystem health remain unverified."
            }
        };
        if let Some(device) = &finding.device {
            writeln!(output, "- {device}: {message}")?;
        } else {
            writeln!(output, "- {message}")?;
        }
    }
    writeln!(
        output,
        "Installation eligibility and available space have not been evaluated."
    )
}

fn write_devices(output: &mut impl Write, devices: &[BlockDevice], depth: usize) -> io::Result<()> {
    for device in devices {
        let filesystem = device.filesystem.as_deref().unwrap_or("unknown filesystem");
        writeln!(
            output,
            "{:indent$}{} ({:?}, {} bytes, {})",
            "",
            device.kernel_name,
            device.kind,
            device.size_bytes,
            filesystem,
            indent = depth * 2,
        )?;
        write_devices(output, &device.children, depth + 1)?;
    }
    Ok(())
}
