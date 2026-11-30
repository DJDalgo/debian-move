//! Storage observations and diagnostic reports shared by the CLI and installer.

use serde::{Deserialize, Serialize};

pub mod plan;

pub const SCAN_SCHEMA_VERSION: u32 = 1;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ScanSource {
    Fixture,
    Live,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Firmware {
    Uefi,
    LegacyOrUnavailable,
    Unknown,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DeviceKind {
    Disk,
    Partition,
    Optical,
    Loop,
    ComplexStorage,
    Other,
}

/// A start offset and size observed by the kernel, both expressed in bytes.
/// Geometry is diagnostic and may change or be incomplete.
#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct PartitionGeometry {
    pub start_bytes: u64,
    pub length_bytes: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct DeviceIdentifiers {
    pub device_path: Option<String>,
    pub partition_table_uuid: Option<String>,
    pub partition_uuid: Option<String>,
    pub filesystem_uuid: Option<String>,
    pub wwn: Option<String>,
    pub mount_points: Option<Vec<String>>,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct BlockDevice {
    pub kernel_name: String,
    pub kind: DeviceKind,
    pub size_bytes: u64,
    pub partition_table: Option<String>,
    pub partition_type: Option<String>,
    pub filesystem: Option<String>,
    pub geometry: Option<PartitionGeometry>,
    pub logical_sector_bytes: Option<u32>,
    pub read_only: bool,
    pub removable: bool,
    pub transport: Option<String>,
    pub mounted: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub identifiers: Option<DeviceIdentifiers>,
    pub children: Vec<BlockDevice>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Severity {
    AttentionRequired,
    Unsupported,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FindingCode {
    UefiNotVerified,
    NoDisksObserved,
    NonGptDisk,
    BitlockerSignature,
    ComplexStorage,
    NtfsCandidate,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct Finding {
    pub code: FindingCode,
    pub severity: Severity,
    pub device: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct ScanReport {
    pub schema_version: u32,
    pub source: ScanSource,
    pub firmware: Firmware,
    pub devices: Vec<BlockDevice>,
    pub findings: Vec<Finding>,
}
