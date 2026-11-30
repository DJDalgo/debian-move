// SPDX-License-Identifier: GPL-3.0-or-later

#include <backend/corebackend.h>
#include <backend/corebackendmanager.h>
#include <core/device.h>
#include <core/partition.h>
#include <core/partitiontable.h>
#include <fs/filesystemfactory.h>
#include <ops/newoperation.h>
#include <util/report.h>

#include <QCoreApplication>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QTextStream>

#include <limits>
#include <memory>
#include <unistd.h>

namespace
{
struct Fixture
{
    QString name;
    QString serial;
    QString size;

    QString path() const { return QStringLiteral("/dev/") + name; }
};

const Fixture synthetic{ "vdb", "MOVELABWINDOWSFIXTUR", "68719476736" };
const Fixture genuine{ "sda", "MOVELABGENUINE", "120259084288" };

QString readText(const QString& path)
{
    QFile input(path);
    return input.open(QIODevice::ReadOnly) ? QString::fromUtf8(input.read(4096)).trimmed()
                                         : QString();
}

QString systemObservation(const QString& program, const QStringList& args)
{
    QProcess process;
    process.setProgram(program);
    process.setArguments(args);
    process.start();
    if (!process.waitForFinished(5000) || process.exitStatus() != QProcess::NormalExit ||
        process.exitCode() != 0) {
        return {};
    }
    return QString::fromUtf8(process.readAllStandardOutput()).trimmed();
}

bool isTaggedGuest(const Fixture& fixture)
{
    return geteuid() == 0 && readText(QStringLiteral("/sys/class/dmi/id/sys_vendor")) == "QEMU"
        && systemObservation(QStringLiteral("/usr/bin/findmnt"), {"-n", "-o", "SOURCE", "/"}) == "/dev/vda1"
        && systemObservation(QStringLiteral("/usr/bin/lsblk"), {"-dn", "-o", "SERIAL", fixture.path()}) == fixture.serial
        && systemObservation(QStringLiteral("/usr/bin/lsblk"), {"-b", "-dn", "-o", "SIZE", fixture.path()}) == fixture.size;
}

int refuse(const QString& message)
{
    QTextStream(stderr) << message << Qt::endl;
    return 3;
}

bool matchesPartition(const Partition& current, const QJsonObject& expected)
{
    return !current.isMounted()
        && current.uuid().compare(expected.value("uuid").toString(), Qt::CaseInsensitive) == 0
        && current.type().compare(expected.value("type_uuid").toString(), Qt::CaseInsensitive) == 0
        && current.firstSector() == expected.value("start_lba").toInteger(-1)
        && current.length() == expected.value("sectors").toInteger(-1);
}
}

int main(int argc, char** argv)
{
    QCoreApplication app(argc, argv);
    const auto flag = app.arguments().value(1);
    const auto* fixture = flag == "--apply-tagged-fixture" ? &synthetic
        : flag == "--apply-tagged-windows-vm" ? &genuine : nullptr;
    if (app.arguments().size() != 2 || !fixture || !isTaggedGuest(*fixture)) {
        return refuse("This test worker runs only on the explicitly tagged disposable fixture disk.");
    }

    QFile input;
    constexpr qint64 inputLimit = 8 * 1024 * 1024;
    if (!input.open(stdin, QIODevice::ReadOnly)) {
        return refuse("Unable to read the reviewed setup proposal.");
    }
    const auto bytes = input.read(inputLimit + 1);
    if (bytes.size() > inputLimit) {
        return refuse("The reviewed setup proposal is too large.");
    }
    const auto document = QJsonDocument::fromJson(bytes).object();
    const auto plan = document.value("plan").toObject();
    const auto preserve = plan.value("preserve").toObject();
    const auto start = plan.value("debian_root_start_lba").toInteger(-1);
    const auto sectors = plan.value("debian_root_sectors").toInteger(-1);
    if (document.value("schema_version").toInt() != 1 || document.value("source") != "live"
        || !document.value("blocker").isNull() || preserve.value("name") != fixture->name
        || plan.value("debian_root_filesystem") != "ext4" || start < 0 || sectors <= 0
        || start > std::numeric_limits<qint64>::max() - sectors) {
        return refuse("The proposal does not describe a new ext4 partition on the fixture.");
    }
    const auto last = start + sectors - 1;

    auto* manager = CoreBackendManager::self();
    if (!manager->load(CoreBackendManager::defaultBackendName()) || !manager->backend()) {
        return refuse("The installed KPMcore backend could not be loaded.");
    }
    FileSystemFactory::init();
    std::unique_ptr<Device> device(manager->backend()->scanDevice(fixture->path()));
    auto* table = device ? device->partitionTable() : nullptr;
    if (!table || table->type() != PartitionTable::gpt
        || device->logicalSize() != preserve.value("sector_bytes").toInteger(-1)
        || device->totalLogical() != preserve.value("total_sectors").toInteger(-1)
        || start < table->firstUsable() || last > table->lastUsable()) {
        return refuse("The fixture geometry differs from the reviewed setup proposal.");
    }

    const auto expected = preserve.value("partitions").toArray();
    qsizetype seen = 0;
    for (auto* partition : table->children()) {
        if (partition->roles().has(PartitionRole::Unallocated)) {
            continue;
        }
        bool matches = false;
        for (const auto& row : expected) {
            if (matchesPartition(*partition, row.toObject())) {
                matches = true;
                break;
            }
        }
        if (!matches || (start <= partition->lastSector() && last >= partition->firstSector())) {
            return refuse("An existing partition differs from the proposal or overlaps Debian’s space.");
        }
        ++seen;
    }
    if (seen != expected.size() || seen != 4 || !isTaggedGuest(*fixture)) {
        return refuse("The expected fixture partitions are no longer present.");
    }

    auto* filesystem = FileSystemFactory::create(FileSystem::Type::Ext4, start, last, device->logicalSize());
    auto* partition = new Partition(table, *device, PartitionRole(PartitionRole::Primary),
                                    filesystem, start, last, QString());
    Report report(nullptr);
    NewOperation operation(*device, partition);
    if (!operation.execute(report)) {
        QTextStream(stderr) << report.toText() << Qt::endl;
        return refuse("KPMcore could not create the fixture partition. Inspect the disk before retrying.");
    }
    QTextStream(stdout) << "KPMcore created the reviewed ext4 partition on the tagged fixture." << Qt::endl;
    return 0;
}
