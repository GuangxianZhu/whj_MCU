/*
 * main.c - 6-way hub on the NuMaker-M55M1 (NuMicro M55M1, BSP StdDriver).
 *
 *   PC  <-- USB (Nu-Link2 virtual COM port) -->  UART0   PB12 = RX, PB13 = TX
 *   board 0 (KM1M7C)  <-->  UART1   A0   = PB6  RX   D1   = PB3  TX
 *   board 1           <-->  UART7   J7.8 = PE2  RX   J7.7 = PE3  TX
 *   board 2           <-->  UART3   D2   = PC9  RX   D3   = PC10 TX
 *   board 3           <-->  UART4   D8   = PI13 RX   D9   = PI12 TX
 *   board 4           <-->  UART5   D6   = PB4  RX   D7   = PB5  TX
 *   board 5           <-->  UART6   D4   = PC11 RX   D5   = PC12 TX   (OFF for now)
 *   (Dx / Ax = the Arduino UNO headers NU2 / NU3 / NU4 of the NuMaker-M55M1,
 *    J7.x = pin x of the header J7.)
 *
 *   Board 1 uses UART7: on the pins J7.7 / J7.8 the chip offers UART7 only.
 *   The UART of each board is this table (s_bus_uart[] below), nothing else.
 *
 *   Board 5 (wrist) is developed separately and is switched off: HUB_BUS_MASK
 *   in hub.h is 0x1F. To switch it on later, change that one line to 0x3F.
 *   While it is off this program does not touch UART6 or the pins D4 / D5.
 *   Wire M55 TX -> KM1M7C RX, M55 RX <- KM1M7C TX, and GND to GND.
 *
 * The packet logic is in hub.c (no hardware in it). This file only moves
 * bytes: each UART receives in an interrupt into a ring buffer, and
 * hub_poll() in while(1) takes the bytes out.
 *
 * UART0 is the PC link, so printf() must not be used in this program.
 *
 * How to build (no new Keil project needed):
 *   1. In the folder of the BSP sample project that already downloads on your
 *      PC (SampleCode\StdDriver\UART_TxRxFunction), rename its main.c to keep it.
 *   2. Copy this main.c and hub.c, hub.h, hub_port.h, motion.c, motion.h,
 *      store.c, store.h into that folder.
 *   3. In Keil: right-click the group "User" -> Add Existing Files to Group
 *      'User'... -> hub.c, motion.c and store.c. The .h files need not be added.
 *   4. Right-click the group "Library" -> Add Existing Files to Group
 *      'Library'... -> go to the BSP folder Library\StdDriver\src -> fmc.c
 *      (the flash driver; clk.c, sys.c and uart.c of that folder are already there).
 *   5. Rebuild, download. Nothing else in the project changes.
 *
 * Green LED (PD5) blinks once a second: the program is running.
 * Yellow LED (PD6) is lit while packets are passing or a motion is playing.
 *
 * Phase 2, buttons on the board (motion.c plays the motion):
 *   BTN0 (PI11): grasp; press again: open
 *   BTN1 (PH1):  pinch; press again: open
 * They only work after the PC has downloaded the pose table (m55_poses.py).
 *
 * Phase 3: the pose table is kept in the last 8 KB page of the first flash
 * bank (STORE_ADDR below), far away from the program. It is read at power-on,
 * so the buttons work with no PC. Reading it moves nothing.
 */
#include "NuMicro.h"
#include "hub.h"
#include "hub_port.h"
#include "motion.h"

/* ---- settings you may need to change ----------------------------------- */
#define PC_BAUD     115200u     /* PC link. Same as M55HUB_BAUD on the PC (default 115200).  */
#define BUS_BAUD    1000000u    /* M55M1 <-> KM1M7C. Same as the KM1M7C PC-side UART.        */
/* ------------------------------------------------------------------------ */

/* Flash page that keeps the pose table: last page of APROM bank 0.
 * The program itself starts at FMC_APROM_BASE and is a few tens of KB. */
#define STORE_ADDR  (FMC_APROM_BANK0_END - FMC_FLASH_PAGE_SIZE)

#define RING_SIZE   2048u                   /* must be a power of 2 */
#define RING_MASK   (RING_SIZE - 1u)
#define NUM_STREAMS (HUB_NUM_BUS + 1u)      /* 6 buses + PC */

typedef struct {
    volatile uint16_t head;         /* written by the interrupt     */
    volatile uint16_t tail;         /* written by the main loop     */
    volatile uint16_t lost;         /* bytes dropped (ring or UART) */
    uint8_t           data[RING_SIZE];
} ring_t;

static ring_t s_ring[NUM_STREAMS];              /* 0..5 = bus, 6 = PC */
static UART_T *const s_bus_uart[HUB_NUM_BUS] = { UART1, UART7, UART3, UART4, UART5, UART6 };
static volatile uint32_t s_ms;

/* ---- interrupts --------------------------------------------------------- */

void SysTick_Handler(void)
{
    s_ms++;
}

static void uart_rx_isr(UART_T *uart, ring_t *ring)
{
    /* Take everything out of the hardware FIFO. Reading clears the
     * "data available" and "receive time-out" interrupt flags. */
    while (!UART_GET_RX_EMPTY(uart)) {
        uint8_t  byte = (uint8_t)UART_READ(uart);
        uint16_t next = (uint16_t)((ring->head + 1u) & RING_MASK);
        if (next != ring->tail) {
            ring->data[ring->head] = byte;
            ring->head = next;
        } else if (ring->lost < 0x7FFFu) {
            ring->lost++;
        }
    }
    if (uart->FIFOSTS & UART_FIFOSTS_RXOVIF_Msk) {
        if (ring->lost < 0x7FFFu) {
            ring->lost++;
        }
    }
    /* Clear the error flags (write 1 to clear). */
    uart->FIFOSTS = UART_FIFOSTS_RXOVIF_Msk | UART_FIFOSTS_BIF_Msk |
                    UART_FIFOSTS_FEF_Msk | UART_FIFOSTS_PEF_Msk;
}

void UART0_IRQHandler(void) { uart_rx_isr(UART0, &s_ring[HUB_STREAM_PC]); }
void UART1_IRQHandler(void) { uart_rx_isr(UART1, &s_ring[0]); }
void UART7_IRQHandler(void) { uart_rx_isr(UART7, &s_ring[1]); }
void UART3_IRQHandler(void) { uart_rx_isr(UART3, &s_ring[2]); }
void UART4_IRQHandler(void) { uart_rx_isr(UART4, &s_ring[3]); }
void UART5_IRQHandler(void) { uart_rx_isr(UART5, &s_ring[4]); }
#if (HUB_BUS_MASK & 0x20u)
void UART6_IRQHandler(void) { uart_rx_isr(UART6, &s_ring[5]); }
#endif

/* ---- the functions hub.c asks for (hub_port.h) --------------------------- */

static int ring_get(ring_t *ring)
{
    uint8_t byte;

    if (ring->tail == ring->head) {
        return -1;
    }
    byte = ring->data[ring->tail];
    ring->tail = (uint16_t)((ring->tail + 1u) & RING_MASK);
    return byte;
}

int hub_port_pc_getc(void)
{
    return ring_get(&s_ring[HUB_STREAM_PC]);
}

void hub_port_pc_write(const uint8_t *data, uint16_t n)
{
    /* The cast: older BSP versions declare the buffer of UART_Write() without
     * "const" (it is only read there). With the cast both versions build clean. */
    UART_Write(UART0, (uint8_t *)data, n);
}

int hub_port_bus_getc(uint8_t ch)
{
    return ring_get(&s_ring[ch]);
}

void hub_port_bus_write(uint8_t ch, const uint8_t *data, uint16_t n)
{
    UART_Write(s_bus_uart[ch], (uint8_t *)data, n);
}

uint32_t hub_port_millis(void)
{
    return s_ms;
}

uint16_t hub_port_rx_lost(uint8_t stream)
{
    return s_ring[stream].lost;
}

/* ---- flash page for the pose table (phase 3) ----------------------------- */

int hub_port_store_read(uint16_t offset, uint8_t *out, uint16_t n)
{
    uint16_t i;
    int ok = 1;

    if ((offset & 3u) || (n & 3u) || (uint32_t)offset + n > HUB_PORT_STORE_SIZE) {
        return 0;
    }
    SYS_UnlockReg();
    FMC_Open();
    for (i = 0; i < n; i += 4u) {
        uint32_t word = FMC_Read(STORE_ADDR + offset + i);
        if (g_FMC_i32ErrCode != 0) {
            ok = 0;
            break;
        }
        out[i]      = (uint8_t)(word & 0xFFu);
        out[i + 1u] = (uint8_t)((word >> 8) & 0xFFu);
        out[i + 2u] = (uint8_t)((word >> 16) & 0xFFu);
        out[i + 3u] = (uint8_t)(word >> 24);
    }
    FMC_Close();
    SYS_LockReg();
    return ok;
}

int hub_port_store_write(const uint8_t *data, uint16_t n)
{
    uint16_t i;
    int ok;

    if ((n & 3u) || n > HUB_PORT_STORE_SIZE) {
        return 0;
    }
    SYS_UnlockReg();
    FMC_Open();
    FMC_ENABLE_AP_UPDATE();
    ok = (FMC_Erase(STORE_ADDR) == 0);
    for (i = 0; ok && i < n; i += 4u) {
        uint32_t word = (uint32_t)data[i] | ((uint32_t)data[i + 1u] << 8) |
                        ((uint32_t)data[i + 2u] << 16) | ((uint32_t)data[i + 3u] << 24);
        ok = (FMC_Write(STORE_ADDR + i, word) == 0);
    }
    FMC_DISABLE_AP_UPDATE();
    FMC_Close();
    SYS_LockReg();
    return ok;
}

/* ---- start-up ------------------------------------------------------------ */

static void SYS_Init(void)
{
    /* The 24 MHz crystal (HXT) clocks the PLL and all UARTs. */
    CLK_EnableXtalRC(CLK_SRCCTL_HXTEN_Msk);
    CLK_WaitClockReady(CLK_STATUS_HXTSTB_Msk);

    /* System clock: APLL0 at 220 MHz from the crystal (same as the BSP samples). */
    CLK_SetBusClock(CLK_SCLKSEL_SCLKSEL_APLL0, CLK_APLLCTL_APLLSRC_HXT, FREQ_220MHZ);
    SystemCoreClockUpdate();

    /* All 7 UARTs run from the 24 MHz crystal: 24 MHz / 24 = exactly 1 Mbps
     * for the boards; 115200 for the PC link comes out 0.16 % fast, well within tolerance. */
    CLK_SetModuleClock(UART0_MODULE, CLK_UARTSEL0_UART0SEL_HXT, CLK_UARTDIV0_UART0DIV(1));
    CLK_SetModuleClock(UART1_MODULE, CLK_UARTSEL0_UART1SEL_HXT, CLK_UARTDIV0_UART1DIV(1));
    CLK_SetModuleClock(UART7_MODULE, CLK_UARTSEL0_UART7SEL_HXT, CLK_UARTDIV0_UART7DIV(1));
    CLK_SetModuleClock(UART3_MODULE, CLK_UARTSEL0_UART3SEL_HXT, CLK_UARTDIV0_UART3DIV(1));
    CLK_SetModuleClock(UART4_MODULE, CLK_UARTSEL0_UART4SEL_HXT, CLK_UARTDIV0_UART4DIV(1));
    CLK_SetModuleClock(UART5_MODULE, CLK_UARTSEL0_UART5SEL_HXT, CLK_UARTDIV0_UART5DIV(1));
#if (HUB_BUS_MASK & 0x20u)
    CLK_SetModuleClock(UART6_MODULE, CLK_UARTSEL0_UART6SEL_HXT, CLK_UARTDIV0_UART6DIV(1));
    CLK_EnableModuleClock(UART6_MODULE);
#endif
    CLK_EnableModuleClock(UART0_MODULE);
    CLK_EnableModuleClock(UART1_MODULE);
    CLK_EnableModuleClock(UART7_MODULE);
    CLK_EnableModuleClock(UART3_MODULE);
    CLK_EnableModuleClock(UART4_MODULE);
    CLK_EnableModuleClock(UART5_MODULE);
    CLK_EnableModuleClock(GPIOB_MODULE);
    CLK_EnableModuleClock(GPIOC_MODULE);
    CLK_EnableModuleClock(GPIOD_MODULE);
    CLK_EnableModuleClock(GPIOE_MODULE);
    CLK_EnableModuleClock(GPIOH_MODULE);
    CLK_EnableModuleClock(GPIOI_MODULE);

    /* Pins. To move a UART to other pins, change the two lines of that UART
     * (the available SET_UARTn_..._Pxx() names are listed in sys.h). */
    SET_UART0_RXD_PB12();   SET_UART0_TXD_PB13();   /* PC, through the Nu-Link2 VCOM */
    SET_UART1_RXD_PB6();    SET_UART1_TXD_PB3();    /* board 0: A0 / D1     */
    SET_UART7_RXD_PE2();    SET_UART7_TXD_PE3();    /* board 1: J7.8 / J7.7 */
    SET_UART3_RXD_PC9();    SET_UART3_TXD_PC10();   /* board 2: D2 / D3     */
    SET_UART4_RXD_PI13();   SET_UART4_TXD_PI12();   /* board 3: D8 / D9     */
    SET_UART5_RXD_PB4();    SET_UART5_TXD_PB5();    /* board 4: D6 / D7     */
#if (HUB_BUS_MASK & 0x20u)
    SET_UART6_RXD_PC11();   SET_UART6_TXD_PC12();   /* board 5: D4 / D5     */
    GPIO_SetPullCtl(PC, BIT11, GPIO_PUSEL_PULL_UP);
#endif

    /* The PB pins are analog-capable: make sure the digital input is on. */
    GPIO_ENABLE_DIGITAL_PATH(PB, BIT3 | BIT4 | BIT5 | BIT6);

    /* A UART line idles high. An RX pin with nothing connected would float
     * and deliver random bytes, so pull every RX pin up. */
    GPIO_SetPullCtl(PB, BIT6 | BIT4, GPIO_PUSEL_PULL_UP);
    GPIO_SetPullCtl(PC, BIT9, GPIO_PUSEL_PULL_UP);
    GPIO_SetPullCtl(PE, BIT2, GPIO_PUSEL_PULL_UP);
    GPIO_SetPullCtl(PI, BIT13, GPIO_PUSEL_PULL_UP);
}

static void uart_start(UART_T *uart, IRQn_Type irq, uint32_t baud)
{
    UART_Open(uart, baud);
    /* Interrupt when 8 bytes wait in the FIFO, or when the line has been
     * quiet for 40 bit times with fewer than 8 waiting (end of a packet). */
    uart->FIFO = (uart->FIFO & ~UART_FIFO_RFITL_Msk) | UART_FIFO_RFITL_8BYTES;
    UART_SetTimeoutCnt(uart, 40);
    UART_EnableInt(uart, UART_INTEN_RDAIEN_Msk | UART_INTEN_RXTOIEN_Msk);
    NVIC_EnableIRQ(irq);
}

int main(void)
{
    uint32_t t_blink = 0, t_traffic = 0, seen = 0;

    SYS_UnlockReg();
    SYS_Init();
    SYS_LockReg();

    /* LEDs are active low: 1 = off. */
    PD5 = 1;
    PD6 = 1;
    GPIO_SetMode(PD, BIT5 | BIT6, GPIO_MODE_OUTPUT);

    /* Buttons: inputs with pull-up, pressed = low. */
    GPIO_SetMode(PI, BIT11, GPIO_MODE_INPUT);
    GPIO_SetMode(PH, BIT1, GPIO_MODE_INPUT);
    GPIO_SetPullCtl(PI, BIT11, GPIO_PUSEL_PULL_UP);
    GPIO_SetPullCtl(PH, BIT1, GPIO_PUSEL_PULL_UP);

    SysTick_Config(SystemCoreClock / 1000u);    /* 1 ms tick */

    hub_init();
    uart_start(UART0, UART0_IRQn, PC_BAUD);
    uart_start(UART1, UART1_IRQn, BUS_BAUD);
    uart_start(UART7, UART7_IRQn, BUS_BAUD);
    uart_start(UART3, UART3_IRQn, BUS_BAUD);
    uart_start(UART4, UART4_IRQn, BUS_BAUD);
    uart_start(UART5, UART5_IRQn, BUS_BAUD);
#if (HUB_BUS_MASK & 0x20u)
    uart_start(UART6, UART6_IRQn, BUS_BAUD);
#endif

    while (1) {
        uint32_t now, total = 0;
        uint8_t  ch;

        hub_poll();

        now = s_ms;
        /* pressed = pin low. motion_button_sample() filters the bouncing and
         * ignores a pin that is low from power-on. */
        if (motion_button_sample(0, (uint8_t)(PI11 == 0u), now)) {
            (void)motion_button(0, now);
        }
        if (motion_button_sample(1, (uint8_t)(PH1 == 0u), now)) {
            (void)motion_button(1, now);
        }

        if ((uint32_t)(now - t_blink) >= 500u) {    /* green: alive */
            t_blink = now;
            PD5 ^= 1;
        }
        for (ch = 0; ch < HUB_NUM_BUS; ch++) {      /* yellow: traffic */
            total += hub_stats()->bus[ch].to_bus + hub_stats()->bus[ch].to_pc;
        }
        if (total != seen || motion_owns_bus()) {
            seen = total;
            t_traffic = now;
            PD6 = 0;
        } else if ((uint32_t)(now - t_traffic) >= 100u) {
            PD6 = 1;
        }
    }
}
