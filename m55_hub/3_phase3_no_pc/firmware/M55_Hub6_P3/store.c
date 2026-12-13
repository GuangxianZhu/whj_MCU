/*
 * store.c - see store.h.
 *
 * What is in the flash page:
 *
 *     'M' '5' '5' 'T'   marker
 *     1                 layout number of this block
 *     0                 not used
 *     length (2 bytes)  number of table bytes that follow
 *     table             what motion_export() produced
 *     CRC-32 (4 bytes)  over everything before it
 *     0xFF ...          up to a multiple of 4 bytes
 */
#include "store.h"
#include "motion.h"
#include "hub_port.h"

#include <string.h>

#define HEAD_LEN     8u
#define CRC_LEN      4u
#define LAYOUT       1u
#define BLOCK_MAX    (HEAD_LEN + MOTION_EXPORT_MAX + CRC_LEN + 3u)

#if BLOCK_MAX > HUB_PORT_STORE_SIZE
#error "the table does not fit in the flash page"
#endif

static uint8_t s_block[HUB_PORT_STORE_SIZE];
static uint8_t s_check[HUB_PORT_STORE_SIZE];
static uint8_t s_state;

static uint32_t crc32(const uint8_t *data, uint16_t n)
{
    uint32_t crc = 0xFFFFFFFFu;
    uint16_t i;
    uint8_t  bit;

    for (i = 0; i < n; i++) {
        crc ^= data[i];
        for (bit = 0; bit < 8u; bit++) {
            crc = (crc & 1u) ? ((crc >> 1) ^ 0xEDB88320u) : (crc >> 1);
        }
    }
    return ~crc;
}

static uint32_t get_u32(const uint8_t *at)
{
    return (uint32_t)at[0] | ((uint32_t)at[1] << 8) | ((uint32_t)at[2] << 16) | ((uint32_t)at[3] << 24);
}

/* Read the block in the flash into buf and check it. Returns the number of
 * table bytes (they start at buf + HEAD_LEN), 0 if there is no good block. */
static uint16_t read_block(uint8_t *buf)
{
    uint16_t len, rest;

    if (!hub_port_store_read(0u, buf, HEAD_LEN)) {
        return 0;
    }
    if (buf[0] != 'M' || buf[1] != '5' || buf[2] != '5' || buf[3] != 'T' ||
        buf[4] != LAYOUT || buf[5] != 0u) {
        return 0;
    }
    len = (uint16_t)(buf[6] | ((uint16_t)buf[7] << 8));
    if (len == 0u || len > MOTION_EXPORT_MAX) {
        return 0;
    }
    rest = (uint16_t)((len + CRC_LEN + 3u) & ~3u);          /* whole words */
    if (!hub_port_store_read(HEAD_LEN, &buf[HEAD_LEN], rest)) {
        return 0;
    }
    if (crc32(buf, (uint16_t)(HEAD_LEN + len)) != get_u32(&buf[HEAD_LEN + len])) {
        return 0;
    }
    return len;
}

void store_load(void)
{
    uint16_t len = read_block(s_block);

    s_state = 0;
    if (len != 0u && motion_import(&s_block[HEAD_LEN], len)) {
        s_state = STORE_SAVED | STORE_LOADED;
    }
}

uint8_t store_save(void)
{
    uint16_t len, total;
    uint32_t crc;

    if (motion_busy()) {
        return MOTION_ERR_BUSY;
    }
    len = motion_export(&s_block[HEAD_LEN], (uint16_t)(sizeof s_block - HEAD_LEN - CRC_LEN - 3u));
    if (len == 0u) {
        return MOTION_ERR_NO_TABLE;
    }
    s_block[0] = 'M'; s_block[1] = '5'; s_block[2] = '5'; s_block[3] = 'T';
    s_block[4] = LAYOUT;
    s_block[5] = 0u;
    s_block[6] = (uint8_t)(len & 0xFFu);
    s_block[7] = (uint8_t)(len >> 8);
    crc = crc32(s_block, (uint16_t)(HEAD_LEN + len));
    total = (uint16_t)(HEAD_LEN + len);
    s_block[total++] = (uint8_t)(crc & 0xFFu);
    s_block[total++] = (uint8_t)((crc >> 8) & 0xFFu);
    s_block[total++] = (uint8_t)((crc >> 16) & 0xFFu);
    s_block[total++] = (uint8_t)(crc >> 24);
    while (total & 3u) {
        s_block[total++] = 0xFFu;
    }

    s_state &= (uint8_t)~STORE_SAVED;
    if (hub_port_store_write(s_block, total) &&
        read_block(s_check) == len && memcmp(s_check, s_block, total) == 0) {
        s_state |= STORE_SAVED;
        return MOTION_OK;
    }
    (void)hub_port_store_write(s_block, 0u);    /* leave nothing half written */
    return MOTION_ERR_FLASH;
}

uint8_t store_forget(void)
{
    if (motion_busy()) {
        return MOTION_ERR_BUSY;
    }
    s_state &= (uint8_t)~STORE_SAVED;
    if (!hub_port_store_write(s_block, 0u) || read_block(s_check) != 0u) {
        return MOTION_ERR_FLASH;
    }
    return MOTION_OK;
}

uint8_t store_state(void)
{
    return s_state;
}
