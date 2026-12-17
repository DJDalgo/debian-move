//! Prefer a small positive list of portable settings to cloning application
//! profiles. No environment expansion, include directives or commands.
use serde::Deserialize;
use serde_json::{Map, Value, json};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    recipe: String,
    text: String,
}

const INVALID: &str = "The selected settings file has an unsupported format.";

pub fn convert(request: Request) -> Result<Option<String>, &'static str> {
    let source = request.text.trim_start_matches('\u{feff}');
    if source.len() > 2 * 1024 * 1024 || source.contains('\0') {
        return Err(INVALID);
    }
    let kind = request.recipe.as_str();
    let result = match kind {
        "git" | "mpv" | "vlc" | "qbittorrent" | "obs_video" | "audacity" => {
            preferences(kind, source)
        }
        "code" | "obs" | "handbrake" => {
            let text = if kind == "code" {
                strip_jsonc(source)?
            } else {
                source.to_owned()
            };
            let doc: Value = serde_json::from_str(&text).map_err(|_| INVALID)?;
            let settings = match kind {
                "code" => code(&doc),
                "obs" => scenes(&doc),
                _ => handbrake(&doc),
            };
            settings.map(|v| serde_json::to_string_pretty(&v).expect("JSON value"))
        }
        _ => return Err(INVALID),
    };
    Ok(result)
}

fn plain(text: &str, max: usize) -> bool {
    !text.is_empty() && text.len() <= max && !text.chars().any(|c| {
        c.is_control() || matches!(c, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}' | '\u{2028}' | '\u{2029}')
    })
}

fn number(text: &str, min: i64, max: i64) -> Option<String> {
    let n: i64 = text.parse().ok()?;
    (min..=max).contains(&n).then(|| n.to_string())
}

fn choose(text: &str, options: &[&str]) -> Option<String> {
    options.contains(&text).then(|| text.to_owned())
}

fn portable_value(kind: &str, section: &str, key: &str, value: &str) -> Option<String> {
    let switch = || choose(value, &["yes", "no", "true", "false", "0", "1"]);
    match (kind, section, key) {
        ("git", "user", "name" | "email")
            if plain(value, 200)
                && !value.contains(['\\', '"', '<', '>'])
                && !value.contains("://") =>
        {
            Some(format!("\"{value}\""))
        }
        ("git", "init", "defaultbranch")
            if plain(value, 100)
                && value.bytes().all(|c| {
                    c.is_ascii_alphanumeric() || matches!(c, b'-' | b'_' | b'.' | b'/')
                }) =>
        {
            Some(value.into())
        }
        ("obs_video", "Video", "BaseCX" | "BaseCY" | "OutputCX" | "OutputCY") => {
            number(value, 80, 16384)
        }
        ("obs_video", "Video", "FPSCommon") => choose(
            value,
            &[
                "10", "20", "24", "25", "29.97", "30", "48", "50", "59.94", "60",
            ],
        ),
        ("obs_video", "Video", "ScaleType") => {
            choose(value, &["bicubic", "bilinear", "lanczos", "area"])
        }
        ("obs_video", "Audio", "SampleRate") => choose(value, &["44100", "48000"]),
        (
            "qbittorrent",
            "BitTorrent",
            "Session\\GlobalDLSpeedLimit"
            | "Session\\GlobalUPSpeedLimit"
            | "Session\\AlternativeGlobalDLSpeedLimit"
            | "Session\\AlternativeGlobalUPSpeedLimit"
            | "Session\\MaxConnections"
            | "Session\\MaxConnectionsPerTorrent"
            | "Session\\MaxActiveDownloads"
            | "Session\\MaxActiveUploads"
            | "Session\\MaxActiveTorrents",
        ) => number(value, -1, 100_000_000),
        (
            "qbittorrent",
            "BitTorrent",
            "Session\\QueueingSystemEnabled"
            | "Session\\Preallocation"
            | "Session\\IgnoreSlowTorrentsForQueueing",
        ) => choose(value, &["true", "false"]),
        ("qbittorrent", "Preferences", "General\\Locale")
            if value.len() <= 16 && value.bytes().all(|c| c.is_ascii_alphabetic() || c == b'_') =>
        {
            Some(value.into())
        }
        (
            "mpv",
            "",
            "keep-open"
            | "fullscreen"
            | "osc"
            | "border"
            | "save-position-on-quit"
            | "sub-visibility",
        ) => switch(),
        ("mpv", "", "volume" | "volume-max") => number(value, 0, 130),
        ("mpv", "", "sub-font-size" | "osd-font-size") => number(value, 6, 160),
        ("mpv", "", "osd-level") => number(value, 0, 3),
        ("mpv", "", "alang" | "slang")
            if value.len() < 60 && value.bytes().all(|c| c.is_ascii_alphabetic() || c == b',') =>
        {
            Some(value.into())
        }
        (
            "vlc",
            "core",
            "fullscreen"
            | "video-on-top"
            | "video-title-show"
            | "sub-autodetect-file"
            | "autoscale"
            | "random"
            | "loop"
            | "repeat",
        ) => choose(value, &["0", "1"]),
        ("vlc", "core", "audio-language" | "sub-language")
            if value.len() < 60 && value.bytes().all(|c| c.is_ascii_alphabetic() || c == b',') =>
        {
            Some(value.into())
        }
        ("vlc", "core", "network-caching" | "file-caching") => number(value, 10, 60000),
        (
            "audacity",
            "SamplingRate",
            "DefaultProjectSampleRate"
            | "DefaultProjectSampleRateChoice"
            | "DefaultProjectSampleRateCustom",
        )
        | ("audacity", "Quality", "DefaultSampleRate") => number(value, 8000, 384000),
        ("audacity", "GUI", "Theme") => choose(
            value,
            &["classic", "dark", "light", "high-contrast", "modern"],
        ),
        ("audacity", "GUI", "ShowSplashScreen" | "ShowTrackNameInWaveform" | "AutoScroll") => {
            switch()
        }
        _ => None,
    }
}

fn preferences(kind: &str, text: &str) -> Option<String> {
    let mut groups = BTreeMap::<String, BTreeMap<String, String>>::new();
    let mut section = String::new();
    for line in text.lines().take(50000) {
        let line = line.trim();
        if line.starts_with('[') {
            section = line
                .trim_start_matches('[')
                .trim_end_matches(']')
                .trim()
                .to_owned();
            if kind == "git" {
                section.make_ascii_lowercase();
            }
            continue;
        }
        if line.starts_with(['#', ';']) {
            continue;
        }
        let Some((key, value)) = line.split_once('=') else {
            continue;
        };
        let mut key = key.trim().to_owned();
        if kind == "git" {
            key.make_ascii_lowercase();
        }
        let mut value = value.trim();
        if value.len() > 1 && value.starts_with('"') && value.ends_with('"') {
            value = &value[1..value.len() - 1];
        }
        if let Some(safe) = portable_value(kind, &section, &key, value) {
            groups.entry(section.clone()).or_default().insert(key, safe);
        }
    }
    if groups.is_empty() {
        return None;
    }
    let mut out = String::new();
    for (group, settings) in groups {
        if !group.is_empty() {
            out.push_str(&format!("[{group}]\n"));
        }
        for (key, value) in settings {
            out.push_str(&format!("{key}={value}\n"));
        }
    }
    Some(out)
}

// VS Code settings are JSON with comments and trailing commas. Track strings so
// slashes and escaped quotes inside a font or theme name remain literal.
fn strip_jsonc(text: &str) -> Result<String, &'static str> {
    let mut chars = text.chars().peekable();
    let mut content = String::new();
    let mut in_string = false;
    let mut comma = None;
    while let Some(c) = chars.next() {
        if in_string {
            content.push(c);
            match c {
                '\\' => content.push(chars.next().ok_or(INVALID)?),
                '"' => in_string = false,
                _ => {}
            }
            continue;
        }
        if c == '/' {
            match chars.next() {
                Some('/') => {
                    for d in chars.by_ref() {
                        if d == '\n' {
                            break;
                        }
                    }
                }
                Some('*') => loop {
                    let d = chars.next().ok_or(INVALID)?;
                    if d == '*' && chars.peek() == Some(&'/') {
                        chars.next();
                        break;
                    }
                },
                _ => return Err(INVALID),
            }
            content.push(' ');
            continue;
        }
        if !c.is_whitespace() {
            if let Some(position) = comma.take() {
                if c == '}' || c == ']' {
                    content.truncate(position);
                }
            }
            if c == ',' {
                comma = Some(content.len());
            }
            if c == '"' {
                in_string = true;
            }
        }
        content.push(c);
    }
    Ok(content)
}

fn code(doc: &Value) -> Option<Value> {
    let mut settings = Map::new();
    for (key, value) in doc.as_object()? {
        let safe = match key.as_str() {
            "editor.fontFamily"
            | "workbench.colorTheme"
            | "workbench.iconTheme"
            | "terminal.integrated.fontFamily" => value
                .as_str()
                .is_some_and(|s| plain(s, 240) && !s.contains("://")),
            "editor.fontSize" | "terminal.integrated.fontSize" => {
                value.as_f64().is_some_and(|n| (6.0..=96.0).contains(&n))
            }
            "editor.tabSize" => value.as_i64().is_some_and(|n| (1..=16).contains(&n)),
            "editor.wordWrap" => matches!(
                value.as_str(),
                Some("on" | "off" | "wordWrapColumn" | "bounded")
            ),
            "editor.lineNumbers" => {
                matches!(value.as_str(), Some("on" | "off" | "relative" | "interval"))
            }
            "workbench.sideBar.location" => matches!(value.as_str(), Some("left" | "right")),
            "editor.insertSpaces"
            | "editor.minimap.enabled"
            | "editor.smoothScrolling"
            | "editor.fontLigatures"
            | "breadcrumbs.enabled"
            | "workbench.statusBar.visible"
            | "explorer.compactFolders"
            | "editor.bracketPairColorization.enabled"
            | "editor.detectIndentation" => value.is_boolean(),
            _ => false,
        };
        if safe {
            settings.insert(key.clone(), value.clone());
        }
    }
    (!settings.is_empty()).then_some(Value::Object(settings))
}

fn safe_name(value: &Value) -> Option<&str> {
    value
        .as_str()
        .filter(|s| plain(s, 160) && !s.contains("://") && !s.contains(['\\', '/', '?', '@']))
}

fn coordinates(value: &Value) -> Option<Value> {
    let x = value["x"].as_f64()?;
    let y = value["y"].as_f64()?;
    (x.abs() <= 100000.0 && y.abs() <= 100000.0).then(|| json!({"x":x,"y":y}))
}

fn scenes(doc: &Value) -> Option<Value> {
    let collection = safe_name(&doc["name"]).unwrap_or("Windows scenes");
    let sources = doc["sources"].as_array()?;
    if sources.len() > 500 {
        return None;
    }
    let mut names = BTreeSet::new();
    let mut order = Vec::new();
    let mut data = Vec::new();
    let mut items_left = 4096_usize;
    // Keep layouts. Do not copy browser sources, scripts, media URLs, text
    // contents, capture devices or streaming credentials. Non-scene sources
    // become labelled, transparent placeholders for reconnecting in OBS.
    for source in sources {
        let Some(name) = safe_name(&source["name"]) else {
            continue;
        };
        if !names.insert(name) {
            continue;
        }
        let settings = &source["settings"];
        if source["id"].as_str() == Some("scene") {
            let mut items = Vec::new();
            for entry in settings["items"].as_array().into_iter().flatten() {
                items_left = items_left.checked_sub(1)?;
                let Some(child) = safe_name(&entry["name"]) else {
                    continue;
                };
                if child == name
                    || !sources.iter().any(|other| {
                        other["name"].as_str() == Some(child)
                            && other["id"].as_str() != Some("scene")
                    })
                {
                    continue;
                }
                let mut item = json!({"name":child,"id":items.len()+1,
                    "visible":entry["visible"].as_bool().unwrap_or(true),
                    "locked":entry["locked"].as_bool().unwrap_or(false)});
                for field in [
                    "pos",
                    "scale",
                    "bounds",
                    "pos_rel",
                    "scale_rel",
                    "bounds_rel",
                ] {
                    if let Some(point) = coordinates(&entry[field]) {
                        item[field] = point;
                    }
                }
                if let Some(rotation) = entry["rot"].as_f64().filter(|v| v.abs() <= 3600.0) {
                    item["rot"] = json!(rotation);
                }
                items.push(item);
            }
            order.push(json!({"name":name}));
            data.push(json!({"name":name,"id":"scene","versioned_id":"scene",
                "settings":{"id_counter":items.len(),"items":items}}));
        } else {
            let color = if source["id"].as_str() == Some("color_source") {
                settings["color"].as_u64().unwrap_or(0).min(u32::MAX.into())
            } else {
                0
            };
            let dim = |key: &str| settings[key].as_u64().unwrap_or(256).clamp(1, 8192);
            data.push(
                json!({"name":name,"id":"color_source","versioned_id":"color_source_v3",
                "settings":{"color":color,"width":dim("width"),"height":dim("height")}}),
            );
        }
    }
    let first = order.first()?["name"].as_str()?;
    Some(
        json!({"name":collection,"sources":data,"scene_order":order,"current_scene":first,
        "current_program_scene":first,"groups":[],"transitions":[]}),
    )
}

fn preset(v: &Value, budget: &mut usize) -> Option<Value> {
    *budget = budget.checked_sub(1)?;
    let name = safe_name(&v["PresetName"])?;
    if v["Folder"] == true {
        let children: Vec<_> = v["ChildrenArray"]
            .as_array()?
            .iter()
            .filter_map(|v| preset(v, budget))
            .collect();
        return (!children.is_empty())
            .then(|| json!({"PresetName":name,"Folder":true,"Type":1,"ChildrenArray":children}));
    }
    if v["Type"] == 0 {
        return None;
    }
    let mut target = json!({"PresetName":name,"Type":1,"Folder":false,"Default":false});
    for key in [
        "VideoEncoder",
        "VideoPreset",
        "VideoProfile",
        "VideoLevel",
        "VideoFramerate",
        "VideoFramerateMode",
        "FileFormat",
        "AudioEncoderFallback",
        "PicturePAR",
        "PictureRotate",
    ] {
        if let Some(s) = v[key].as_str().filter(|s| {
            plain(s, 64)
                && s.bytes()
                    .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'.' | b'-' | b'_' | b' '))
        }) {
            target[key] = json!(s);
        }
    }
    for key in [
        "PictureWidth",
        "PictureHeight",
        "VideoAvgBitrate",
        "VideoQualityType",
        "VideoQualitySlider",
        "PictureModulus",
        "PictureTopCrop",
        "PictureBottomCrop",
        "PictureLeftCrop",
        "PictureRightCrop",
    ] {
        if v[key].as_f64().is_some_and(|f| f.abs() <= 100000.0) {
            target[key] = v[key].clone();
        }
    }
    for key in [
        "VideoTwoPass",
        "VideoMultiPass",
        "PictureKeepRatio",
        "Optimize",
        "ChapterMarkers",
    ] {
        if v[key].is_boolean() {
            target[key] = v[key].clone();
        }
    }
    target["VideoEncoder"].is_string().then_some(target)
}

fn handbrake(doc: &Value) -> Option<Value> {
    let mut budget = 512;
    let presets: Vec<_> = doc["PresetList"]
        .as_array()?
        .iter()
        .filter_map(|v| preset(v, &mut budget))
        .collect();
    if presets.is_empty() {
        return None;
    }
    let mut portable = json!({"PresetList":presets});
    for key in ["VersionMajor", "VersionMinor", "VersionMicro"] {
        portable[key] = json!(doc[key].as_u64()?.min(100_000));
    }
    Some(portable)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn transform(kind: &str, text: &str) -> Option<String> {
        convert(Request {
            recipe: kind.into(),
            text: text.into(),
        })
        .unwrap()
    }

    #[test]
    fn git_identity_excludes_helpers_and_includes() {
        let config = "[user]\nname = Alice\nemail = alice@example.test\n[credential]\nhelper=secret\n[include]\npath=secret\n[alias]\nfoo=secret";
        let result = transform("git", config).unwrap();
        assert_eq!(
            result,
            "[user]\nemail=\"alice@example.test\"\nname=\"Alice\"\n"
        );
        assert!(transform("git", "[user]\nname=abc\\\n[include]\npath=hidden").is_none());
    }

    #[test]
    fn code_jsonc_never_transfers_exec_hooks() {
        let data = r#"{
            // Portable settings
            "editor.fontSize":16,
            "editor.fontFamily":"Mono // Typeface",
            "terminal.integrated.profiles.linux": {"data":"secret"},
            "git.path":"secret",
            "files.exclude":{"secret":true}, /* comment */
        }"#;
        let result = transform("code", data).unwrap();
        assert!(!result.contains("secret"));
        assert!(result.contains("Mono // Typeface"));
        assert_eq!(
            serde_json::from_str::<Value>(&result).unwrap()["editor.fontSize"],
            16
        );
    }

    #[test]
    fn switches_and_speed_limits_are_bounded() {
        for (kind, sample, found) in [
            (
                "mpv",
                "volume=90\nscript=secret\nvolume-max=900\n[auto]\nvolume=17",
                "volume=90",
            ),
            ("vlc", "[core]\nfullscreen=1\nproxy=secret", "fullscreen=1"),
            (
                "audacity",
                "[GUI]\nTheme=dark\n[Paths]\ntmp=secret",
                "Theme=dark",
            ),
            (
                "obs_video",
                "[Video]\nBaseCX=1920\n[Stream]\nKey=secret",
                "BaseCX=1920",
            ),
            (
                "qbittorrent",
                "[BitTorrent]\nSession\\MaxConnections=250\n[Preferences]\nWebUI\\Password=secret",
                "MaxConnections=250",
            ),
        ] {
            let value = transform(kind, sample).unwrap();
            assert!(value.contains(found));
            assert!(!value.contains("secret") && !value.contains("900"));
        }
    }

    #[test]
    fn obs_keeps_positions_but_drops_remote_sources() {
        let value = json!({"name":"Foo","sources":[{"name":"Main","id":"scene","settings":{"items":[
            {"name":"Overlay","pos":{"x":35,"y":14,"token":"secret"}}]}},
            {"name":"Overlay","id":"browser_source","settings":{"url":"https://example.test/secret"}}]});
        let result = transform("obs", &value.to_string()).unwrap();
        assert!(result.contains("Overlay") && result.contains("35.0"));
        assert!(!result.contains("secret") && !result.contains("browser_source"));
    }

    #[test]
    fn handbrake_retains_custom_presets_only() {
        let doc = json!({"VersionMajor":50,"VersionMinor":2,"VersionMicro":0,"PresetList":[
            {"PresetName":"Web","Type":1,"VideoEncoder":"x264","VideoQualitySlider":22,"VideoOptionExtra":"secret"},
            {"PresetName":"Default","Type":0,"VideoEncoder":"x264"}]});
        let result = transform("handbrake", &doc.to_string()).unwrap();
        assert!(!result.contains("secret"));
        let value: Value = serde_json::from_str(&result).unwrap();
        assert_eq!(value["PresetList"].as_array().unwrap().len(), 1);
    }
}
