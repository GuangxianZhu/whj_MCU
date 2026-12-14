/*
 * pose_table.h - the pose table built into the firmware (optional).
 *
 * As it comes from the repository this file holds NO table: the M55M1 starts
 * with an empty table and waits for "m55_poses.py download", as before.
 *
 * To build the table of YOUR hand into the firmware:
 *   1. python m55_poses.py download <config.yaml>
 *      (once, with orca_core. It saves the table on the PC before it talks to
 *      the M55M1, so the saved file is good even if the download itself fails.)
 *   2. python m55_poses.py make-header
 *      (writes a new pose_table.h from the saved file; no M55M1 needed)
 *   3. Copy that pose_table.h over this file. Rebuild, download.
 * After power-on the buttons then work with no PC and no download.
 *
 * The table belongs to ONE hand and ONE calibration. After a new calibration
 * make the header again. Before every move the M55M1 still checks the control
 * mode and the position of every motor and refuses to move if they do not fit.
 * Reading the table at power-on sends nothing to the boards.
 *
 * This file is only included by hub.c. It need not be added to the Keil project.
 */
#ifndef POSE_TABLE_H
#define POSE_TABLE_H

#define POSE_TABLE_LEN 0

#endif
