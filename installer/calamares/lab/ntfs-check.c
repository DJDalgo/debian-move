/* SPDX-License-Identifier: GPL-3.0-or-later */

#include <stddef.h>
#include <stdarg.h>
#include <stdlib.h>
#include <time.h>
#include <sys/stat.h>
#include <sys/types.h>

#include <ntfs-3g/volume.h>
#include <ntfs-3g/logfile.h>

enum { UNREADABLE = 2, DIRTY = 3, HIBERNATED = 4, JOURNAL = 5, CACHED = 6 };

static int journal_status(ntfs_volume *volume)
{
    ntfs_inode *inode = ntfs_inode_open(volume, FILE_LogFile);
    if (!inode)
        return JOURNAL;

    int status = JOURNAL;
    ntfs_attr *journal = ntfs_attr_open(inode, AT_DATA, AT_UNNAMED, 0);
    if (journal) {
        RESTART_PAGE_HEADER *restart = NULL;
        if (ntfs_check_logfile(journal, &restart) && ntfs_is_logfile_clean(journal, restart))
            status = restart && restart->major_ver == const_cpu_to_le16(2) ? CACHED : EXIT_SUCCESS;
        free(restart);
        ntfs_attr_close(journal);
    }
    return ntfs_inode_close(inode) == 0 ? status : JOURNAL;
}

int main(int argc, char *argv[])
{
    if (argc != 2)
        return UNREADABLE;

    ntfs_volume *volume = ntfs_mount(argv[1], NTFS_MNT_RDONLY | NTFS_MNT_FORENSIC);
    if (!volume)
        return UNREADABLE;

    int status = EXIT_SUCCESS;
    /* A pending post-resize check must never mask a hibernated system. */
    if (ntfs_volume_check_hiberfile(volume, 0) != 0)
        status = HIBERNATED;
    else if (volume->flags & VOLUME_IS_DIRTY)
        status = DIRTY;
    else
        status = journal_status(volume);
    return ntfs_umount(volume, FALSE) == 0 ? status : UNREADABLE;
}
