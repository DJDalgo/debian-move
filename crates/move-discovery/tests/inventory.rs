use std::io::Read;

use move_core::{DeviceKind, FindingCode, Firmware, ScanSource, Severity};
use move_discovery::{ScanError, scan_fixture};

const GPT: &[u8] = include_bytes!("../../../tests/fixtures/basic-gpt.json");
const UNSUPPORTED: &[u8] = include_bytes!("../../../tests/fixtures/unsupported.json");

#[test]
fn decodes_gpt_geometry_in_kernel_sectors_and_preserves_device_hierarchy() {
    let report = scan_fixture(GPT, true).unwrap();
    assert_eq!(report.source, ScanSource::Fixture);
    assert_eq!(report.firmware, Firmware::Uefi);
    let disk = &report.devices[0];
    assert_eq!(disk.kind, DeviceKind::Disk);
    assert_eq!(disk.partition_table.as_deref(), Some("gpt"));
    assert_eq!(disk.children.len(), 4);
    let efi = &disk.children[0];
    assert_eq!(efi.logical_sector_bytes, Some(4096));
    assert_eq!(efi.geometry.as_ref().unwrap().start_bytes, 1_048_576);
    assert_eq!(efi.geometry.as_ref().unwrap().length_bytes, 272_629_760);
    let candidate = &disk.children[2];
    assert_eq!(candidate.mounted, Some(false));
    assert_eq!(disk.children[3].mounted, Some(true));
    assert_eq!(report.findings.len(), 1);
    assert_eq!(report.findings[0].code, FindingCode::NtfsCandidate);
    assert_eq!(report.findings[0].severity, Severity::AttentionRequired);
    assert_eq!(report.findings[0].device.as_deref(), Some("nvme0n1p3"));
}

#[test]
fn redacts_mount_paths_and_identifiers_by_default() {
    let report = scan_fixture(GPT, false).unwrap();
    assert!(report.devices[0].identifiers.is_none());
    assert!(
        report.devices[0]
            .children
            .iter()
            .all(|child| child.identifiers.is_none())
    );
    let report = scan_fixture(GPT, true).unwrap();
    let identifiers = report.devices[0].children[3].identifiers.as_ref().unwrap();
    assert_eq!(
        identifiers.mount_points.as_deref().unwrap(),
        ["/media/Sample User/Recovery"]
    );
}

#[test]
fn reports_read_only_indicators_for_encryption_and_complex_storage() {
    let report = scan_fixture(UNSUPPORTED, false).unwrap();
    let codes = report
        .findings
        .iter()
        .map(|finding| finding.code)
        .collect::<Vec<_>>();
    assert_eq!(
        codes,
        [
            FindingCode::UefiNotVerified,
            FindingCode::NonGptDisk,
            FindingCode::BitlockerSignature,
            FindingCode::ComplexStorage,
            FindingCode::ComplexStorage,
        ]
    );
    assert_eq!(report.devices[0].children[1].mounted, None);
}

#[test]
fn rejects_malformed_unknown_version_and_overflowing_geometry() {
    let fixture = std::str::from_utf8(GPT).unwrap();
    for invalid in [
        "{".into(),
        fixture.replace("\"schema_version\": 1", "\"schema_version\": 99"),
        fixture.replace("\"start\": 2048", "\"start\": 18446744073709551615"),
        fixture.replace("\"ro\": false", "\"ro\": 0"),
    ] {
        assert!(matches!(
            scan_fixture(invalid.as_bytes(), false),
            Err(ScanError::InvalidInput)
        ));
    }
}

#[test]
fn bounds_diagnostic_input() {
    let oversized = std::io::repeat(b' ').take(8 * 1024 * 1024 + 1);
    assert!(matches!(
        scan_fixture(oversized, false),
        Err(ScanError::InputTooLarge)
    ));
}
