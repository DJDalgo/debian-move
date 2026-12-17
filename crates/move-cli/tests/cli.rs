use std::io::Write;
use std::path::Path;
use std::process::{Command, Output, Stdio};

use serde_json::{Value, json};

fn cli(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_debian-move"))
        .args(args)
        .output()
        .unwrap()
}

fn parse(output: &Output) -> Value {
    serde_json::from_slice(&output.stdout).unwrap()
}

fn json_command(args: &[&str], request: &Value) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_debian-move"))
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(&serde_json::to_vec(request).unwrap())
        .unwrap();
    child.wait_with_output().unwrap()
}

fn proposal(evidence: &Value) -> Value {
    let output = json_command(&["propose", "--evidence", "-"], evidence);
    assert!(output.status.success());
    parse(&output)
}

#[test]
fn appbridge_labels_native_clients_and_community_alternatives() {
    let output = json_command(
        &["appbridge-inventory"],
        &json!([
            {"name": "SpotifyAB.SpotifyMusic", "scope": "store_registration"},
            {"name": "TIDAL", "scope": "system"},
            {"name": "Roblox Player", "scope": "user"},
            {"name": "Roblox Studio", "scope": "user"},
            {"name": "Roblox Studio", "scope": "system"},
            {"name": "Unknown registered app", "scope": "system"}
        ]),
    );
    assert!(output.status.success());
    let rows = parse(&output);
    let rows = rows.as_array().unwrap();
    assert_eq!(rows.len(), 5);
    assert_eq!(rows[0]["package"], "flatpak:org.vinegarhq.Sober");
    assert_eq!(rows[0]["match"], "alternative");
    assert_eq!(rows[1]["package"], "flatpak:org.vinegarhq.Vinegar");
    assert_eq!(rows[2]["package"], "flatpak:com.spotify.Client");
    assert_eq!(rows[2]["match"], "native");
    assert_eq!(rows[3]["package"], "flatpak:io.github.nokse22.high-tide");
    assert!(rows[4]["package"].is_null());
    let invalid = json_command(
        &["appbridge-install"],
        &json!(["flatpak:arbitrary.remote.App"]),
    );
    assert_eq!(invalid.status.code(), Some(3));
    assert!(invalid.stdout.is_empty());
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
fn setup_never_shrinks_windows_without_optional_probe_evidence() {
    let mut evidence = setup_evidence();
    evidence["disks"][0]["partitions"][2]["sectors"] = Value::from(65_000_000_u64);
    let result = proposal(&evidence);
    assert_eq!(result["blocker"], "insufficient_unallocated_space");
    assert!(result["plan"].is_null());
    let oversized = parse(&cli(&["propose", "--size-gib", "120"]));
    assert_eq!(oversized["blocker"], "requested_capacity_unavailable");
}

#[test]
fn shrink_plan_reuses_adjacent_space_and_keeps_the_start_of_windows() {
    let mut evidence = setup_evidence();
    let first = 70_912_u64;
    let gib_sectors = 262_144_u64;
    let windows_sectors = 160 * gib_sectors;
    let recovery_start = first + windows_sectors + 8 * gib_sectors;
    evidence["disks"][0]["partitions"][3]["start_lba"] = recovery_start.into();
    evidence["disks"][0]["last_usable_lba"] = (recovery_start + gib_sectors - 1).into();
    evidence["disks"][0]["total_sectors"] = (recovery_start + gib_sectors + 5).into();
    evidence["ntfs_resize"] = serde_json::json!({
        "disk_uuid": evidence["disks"][0]["uuid"],
        "partition_uuid": evidence["windows"][0]["system_uuid"],
        "filesystem_uuid": "FACA0000FACA0001",
        "device_bytes": 160_u64 << 30,
        "minimum_bytes": 80_u64 << 30,
    });
    let report = proposal(&evidence);
    assert!(report["blocker"].is_null());
    let plan = &report["plan"];
    assert_eq!(plan["maximum_gib"], 80);
    assert_eq!(plan["capacity_gib"], 64);
    assert_eq!(plan["windows_shrink"]["original_sectors"], windows_sectors);
    assert_eq!(plan["windows_shrink"]["new_sectors"], 104 * gib_sectors);
    assert_eq!(plan["debian_root_start_lba"], first + 104 * gib_sectors);
    assert_eq!(
        plan["preserve"]["partitions"],
        evidence["disks"][0]["partitions"]
    );

    evidence["ntfs_resize"]["device_bytes"] = (159_u64 << 30).into();
    assert_eq!(proposal(&evidence)["blocker"], "resize_evidence_unverified");
}

#[test]
fn setup_prefers_existing_space_even_when_ntfs_can_shrink() {
    let mut evidence = setup_evidence();
    evidence["ntfs_resize"] = serde_json::json!({
        "disk_uuid": evidence["disks"][0]["uuid"],
        "partition_uuid": evidence["windows"][0]["system_uuid"],
        "filesystem_uuid": "FACA0000FACA0001",
        "device_bytes": 160_u64 << 30,
        "minimum_bytes": 80_u64 << 30,
    });
    let report = proposal(&evidence);
    assert!(report["blocker"].is_null());
    assert_eq!(report["plan"]["capacity_gib"], 64);
    assert!(report["plan"].get("windows_shrink").is_none());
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
