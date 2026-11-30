/* SPDX-License-Identifier: GPL-3.0-or-later */

#include <stddef.h>
#include <stdarg.h>
#include <stdlib.h>
#include <time.h>
#include <sys/stat.h>
#include <sys/types.h>

#include <ntfs-3g/volume.h>
#include <ntfs-3g/logfile.h>

static int clean_journal(ntfs_volume *volume)
{
    ntfs_inode *inode = ntfs_inode_open(volume, FILE_LogFile);
    if (!inode)
        return 0;

    int clean = 0;
    ntfs_attr *journal = ntfs_attr_open(inode, AT_DATA, AT_UNNAMED, 0);
    if (journal) {
        RESTART_PAGE_HEADER *restart = NULL;
        clean = ntfs_check_logfile(journal, &restart)
            && ntfs_is_logfile_clean(journal, restart)
            && (!restart || restart->major_ver != const_cpu_to_le16(2));
        free(restart);
        ntfs_attr_close(journal);
    }
    return ntfs_inode_close(inode) == 0 && clean;
}

int main(int argc, char *argv[])
{
    if (argc != 2)
        return EXIT_FAILURE;

    ntfs_volume *volume = ntfs_mount(argv[1], NTFS_MNT_RDONLY | NTFS_MNT_FORENSIC);
    if (!volume)
        return EXIT_FAILURE;

    int clean = !(volume->flags & VOLUME_IS_DIRTY)
        && ntfs_volume_check_hiberfile(volume, 0) == 0
        && clean_journal(volume);
    return ntfs_umount(volume, FALSE) == 0 && clean ? EXIT_SUCCESS : EXIT_FAILURE;
}
