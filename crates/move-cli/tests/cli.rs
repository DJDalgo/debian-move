use std::io::Write;
use std::path::Path;
use std::process::{Command, Output, Stdio};

use serde_json::Value;

fn cli(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_debian-move"))
        .args(args)
        .output()
        .unwrap()
}

fn parse(output: &Output) -> Value {
    serde_json::from_slice(&output.stdout).unwrap()
}

fn proposal(evidence: &Value) -> Value {
    let mut child = Command::new(env!("CARGO_BIN_EXE_debian-move"))
        .args(["propose", "--evidence", "-"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(&serde_json::to_vec(evidence).unwrap())
        .unwrap();
    let output = child.wait_with_output().unwrap();
    assert!(output.status.success());
    parse(&output)
}

fn setup_evidence() -> Value {
    serde_json::from_str(include_str!("../../../tests/fixtures/setup-gpt.json")).unwrap()
}

#[test]
fn proposes_aligned_space_and_preserves_all_four_windows_partitions() {
    let result = parse(&cli(&["propose", "--size-gib", "48"]));
    assert_eq!(result["source"], "fixture");
    assert!(result["blocker"].is_null());
    let plan = &result["plan"];
    assert_eq!(plan["capacity_gib"], 48);
    assert_eq!(plan["debian_root_start_lba"], 42_013_952);
    assert_eq!(plan["debian_root_sectors"], 48 * 262_144);
    assert_eq!(
        plan["preserve"]["partitions"],
        setup_evidence()["disks"][0]["partitions"]
    );
    assert_eq!(plan["windows_efi_path"], "/EFI/Microsoft/Boot/bootmgfw.efi");
    let grub = plan["windows_grub_entry"].as_str().unwrap();
    assert!(grub.contains("--fs-uuid --set=root "));
    assert!(grub.contains("chainloader /EFI/Microsoft/Boot/bootmgfw.efi"));
}

#[test]
fn setup_refuses_unverified_or_busy_disks_and_duplicate_identities() {
    let evidence = setup_evidence();
    for (path, value, blocker) in [
        (
            "/firmware",
            Value::String("unknown".into()),
            "uefi_required",
        ),
        (
            "/secure_boot",
            Value::String("enabled".into()),
            "secure_boot_needs_review",
        ),
        ("/layout_complete", Value::Bool(false), "layout_unverified"),
        ("/windows", Value::Array(vec![]), "windows_not_verified"),
        (
            "/disks/0/partitions/2/in_use",
            Value::Bool(true),
            "disk_in_use",
        ),
        (
            "/disks/0/partitions/2/start_lba",
            Value::from(256),
            "layout_unverified",
        ),
        (
            "/disks/0/partitions/2/uuid",
            evidence["disks"][0]["partitions"][0]["uuid"].clone(),
            "layout_unverified",
        ),
    ] {
        let mut changed = evidence.clone();
        *changed.pointer_mut(path).unwrap() = value;
        let result = proposal(&changed);
        assert_eq!(result["blocker"], blocker, "case {path}");
        assert!(result["plan"].is_null());
    }
}

#[test]
fn setup_never_shrinks_windows_to_satisfy_a_space_request() {
    let mut evidence = setup_evidence();
    evidence["disks"][0]["partitions"][2]["sectors"] = Value::from(65_000_000_u64);
    let result = proposal(&evidence);
    assert_eq!(result["blocker"], "insufficient_unallocated_space");
    assert!(result["plan"].is_null());
    let oversized = parse(&cli(&["propose", "--size-gib", "120"]));
    assert_eq!(oversized["blocker"], "requested_capacity_unavailable");
}

#[test]
fn scan_defaults_to_a_redacted_fixture() {
    let output = cli(&["scan", "--json"]);
    assert!(output.status.success());
    assert!(output.stderr.is_empty());
    let report = parse(&output);
    assert_eq!(report["schema_version"], 1);
    assert_eq!(report["source"], "fixture");
    assert_eq!(report["devices"][0]["kind"], "disk");
    let stdout = String::from_utf8(output.stdout).unwrap();
    assert!(!stdout.contains("identifiers"));
    assert!(!stdout.contains("Sample User"));
    assert!(!stdout.contains("b0000000"));
}

#[test]
fn accepts_explicit_fixture_and_opt_in_identifiers() {
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/fixtures/unsupported.json");
    let output = cli(&[
        "scan",
        "--fixture",
        path.to_str().unwrap(),
        "--json",
        "--include-identifiers",
    ]);
    assert!(output.status.success());
    let report = parse(&output);
    assert_eq!(report["firmware"], "legacy_or_unavailable");
    assert!(report["devices"][0]["identifiers"].is_object());
}

#[test]
fn reports_input_errors_with_exit_code_and_without_leaking_paths() {
    let output = cli(&[
        "scan",
        "--fixture",
        "private-missing-fixture.json",
        "--json",
    ]);
    assert_eq!(output.status.code(), Some(3));
    assert_eq!(parse(&output)["error"]["code"], "input_unreadable");
    assert!(
        !String::from_utf8(output.stdout)
            .unwrap()
            .contains("private-missing")
    );
}

#[test]
fn rejects_ambiguous_source_arguments() {
    let output = cli(&["scan", "--live", "--fixture", "unused.json"]);
    assert_eq!(output.status.code(), Some(2));
}
