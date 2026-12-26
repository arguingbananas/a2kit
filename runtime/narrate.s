; narrate.s - a2kit narrated video: speech on a Mockingboard under a hi-res picture,
; both streamed through the Super Serial Card, decoded and played by the 6502.
;
; One pass of the loop per speech sample, paced by the Mockingboard's VIA 1 timer 1
; running free (188 cycles unless the host sets another period: about 5428 a second).
; A sample is the sum of two volume levels, on channels A and B of the left AY (tone and
; noise off, so a volume register is an output level): 136 different sums, not 16 levels.
; Selecting a register costs as much as writing one, so the channels take turns: the first
; level goes to the one still selected, then the other is selected and gets the second.
; A pass:
;   1. waits for the timer
;   2. writes this sample's first level, clears the timer's flag
;   3. polls the serial card; a byte goes into the ring ($8000-$BFFF, 16 KB)
;   4. writes the second level, and reads the next sample: a byte with both levels in it,
;      looked up in two tables (LEVEL1, LEVEL2)
;   5. polls the serial card again
;   6. does one picture step: a small state machine that takes at most one byte from
;      the ring (op bytes are the low byte of their handler, all on one page)
;   7. waits for the next sample's time, polling the serial card
; The host sends each byte as 8 data bits, mark parity and 2 stop bits: the 6551 (8N1)
; takes the parity bit for the stop bit, so bytes come at most every 106 cycles, and it
; holds only one: it is read 8 cycles after a poll sees it, so no two polls may be more
; than 98 apart, page changes in the ring included (the ring is $80-$BF: only page $C0 has
; bit 6 set, and ASL turns it back into $80, so a page change is INC, BIT, BVC and maybe
; ASL; reading into a new page polls as well: rpage). test_narrate checks it.
; Passes may differ in length: the timer keeps the samples evenly spaced, and a long
; pass only makes that one sample late (counted in `late`). The player never catches up a
; sample that is a whole period late: the host's plan keeps far from that.
;
; The host sends one stream in the order the passes use it: the speech byte, then the
; picture step's byte if it takes one. The player waits for 40 pages in the ring before it
; starts; the host keeps the ring ahead from then on.
;
; Picture steps (op, operands):  NOP | WAIT n | AT lo hi | COPY n bytes... | FILL n v |
;   SKIP n | PUT n (d v)... | SHOW1 | SHOW2 | END     (n = 0 means 256. COPY and FILL move
;   the screen pointer on with each byte; PUT moves it on by d, then stores v there, and
;   leaves it on that byte)
; A key stops it. Returns with carry clear, both AYs silent.
;
; Build: ca65 -I runtime runtime/narrate.s -o narrate.o
;        ld65 -C runtime/narrate.cfg narrate.o -o narrate.bin

rp      = $06                   ; 2 bytes: ring read pointer (low byte 0); Y is the index
lev1    = $08                   ; the next sample's first and second level
lev2    = $09
reg     = $0A                   ; the volume register the next second level is for: 8 (channel A) or 9 (B)
cnt     = $0B                   ; picture step counter
fval    = $0C                   ; FILL's value
spage   = $0D                   ; (set-up only) the slot's page
wp      = $0E                   ; 2 bytes: ring write pointer, used as (wp-4,x) with X = 4
sp      = $10                   ; 2 bytes: the screen pointer, used as (sp-4,x) with X = 4
lz      = $12                   ; 3 bytes: late samples (copied to `late` at the end)

        .include "config.inc"   ; SLOT: the Super Serial Card's
ACIA_D  = $C088 + SLOT * 16     ; absolute, not ,x: X stays 4 (AY_INACTIVE) while it plays
ACIA_S  = $C089 + SLOT * 16
KBD     = $C000
KBDSTRB = $C010
TXTCLR  = $C050
MIXCLR  = $C052
PAGE1   = $C054
PAGE2   = $C055
HIRES   = $C057

RING    = $80                   ; ring: pages $80-$BF
PREFILL = 40                    ; pages in the ring before the first sample (10 KB: the
                                ; host's lead is built before play starts, not during it)

V_ORB   = $00                   ; VIA registers (VIA 1 at $Cn00, VIA 2 at $Cn80)
V_ORA   = $01
V_DDRB  = $02
V_DDRA  = $03
V_T1CL  = $04
V_T1CH  = $05
V_T1LL  = $06
V_ACR   = $0B
V_IFR   = $0D
V_IER   = $0E
VIA2    = $80
VB      = $C400                 ; written for slot 4: start patches the high bytes (ptab)

AY_INACTIVE = 4
AY_LATCH    = 7
AY_WRITE    = 6
AY_RESET    = 0
PERIOD      = 188               ; cycles per sample (the default)
THR         = 28                ; see the wait
DRAIN       = 90                ; see drain
LEVEL1      = $1E00             ; 2 pages of tables, made by start
LEVEL2      = $1F00
        .assert vend <= LEVEL1, error, "the player runs into its tables"

; Poll the serial card; a byte goes into the ring (X = 4). 9 cycles with nothing, 22 with a
; byte, 33 or 38 at a page change. Leaves A changed.
.macro  POLL
        .local  @no
        lda ACIA_S
        and #8
        beq @no
        lda ACIA_D
        sta (wp-4,x)
        inc wp
        bne @no
        inc wp+1
        bit wp+1
        bvc @no
        asl wp+1                ; $C0 -> $80
@no:
.endmacro

; A = the next ring byte: 10 cycles. At a page change (one byte in 256) a subroutine takes about
; 50 more, and polls the serial card.
.macro  RD
        .local  @k
        lda (rp),y
        iny
        bne @k
        jsr rpage
@k:
.endmacro

        .segment "CODE"
entry:  jmp start
slot:   .byte 4                 ; $0C03: the Mockingboard's slot (1-7), set by the host
late:   .byte 0, 0, 0           ; $0C04: samples that came late (the pass ran over)
status: .byte 0                 ; $0C07: 0 running, 1 END, 2 key, 3 no card slot
period: .byte PERIOD-2          ; $0C08: timer latch: cycles per sample, less 2 (set by the host)

start:  sei
        cld
        bit KBDSTRB             ; forget a key pressed before
        lda #0
        sta lz
        sta lz+1
        sta lz+2
        lda slot
        and #7
        bne @ok
        lda #3
        sta status
        clc
        rts
@ok:    ora #$C0
        sta spage
        ldx #0
@pat:   lda ptab,x
        sta wp
        lda ptab+1,x
        sta wp+1
        ldy #0
        lda spage
        sta (wp),y
        inx
        inx
        cpx #ptabn
        bne @pat
        ; both AYs: ports out, reset, then the left one ready for samples
        lda #$FF
p01:    sta VB+V_DDRA
p02:    sta VB+VIA2+V_DDRA
        lda #7
p03:    sta VB+V_DDRB
p04:    sta VB+VIA2+V_DDRB
        lda #AY_RESET
p05:    sta VB+V_ORB
p06:    sta VB+VIA2+V_ORB
        lda #AY_INACTIVE
p07:    sta VB+V_ORB
p08:    sta VB+VIA2+V_ORB
        lda #7                  ; mixer: tones and noise off
        ldx #$3F
        jsr ayset
        ldx #0                  ; what a speech byte says: the first level, the second
@tab:   txa
        and #$0F
        sta LEVEL2,x
        txa
        lsr a
        lsr a
        lsr a
        lsr a
        sta LEVEL1,x
        inx
        bne @tab
        lda #9
        sta reg
        lda #8                  ; channel A's volume: selected for the first sample
p09:    sta VB+V_ORA
        lda #AY_LATCH
p10:    sta VB+V_ORB
        lda #AY_INACTIVE
p11:    sta VB+V_ORB
        ; the screen: hi-res page 1, full screen
        bit HIRES
        bit MIXCLR
        bit PAGE1
        bit TXTCLR
        ; the timers: free running, no VIA interrupts. VIA 2's timer 1, started 4 cycles
        ; after VIA 1's, is a clock the wait can read without touching VIA 1's flag.
        lda #$7F
p12:    sta VB+V_IER
p13:    sta VB+VIA2+V_IER
        lda #$40
p14:    sta VB+V_ACR
p15:    sta VB+VIA2+V_ACR
        lda period
p16:    sta VB+V_T1LL
p17:    sta VB+VIA2+V_T1LL
        lda #0
p18:    sta VB+V_T1CH
p19:    sta VB+VIA2+V_T1CH
        ; the ring
        lda #0
        sta rp
        sta wp
        sta lev1                ; (the first pass plays silence)
        sta lev2
        sta status
        lda #RING
        sta rp+1
        sta wp+1
        ldx #AY_INACTIVE        ; for the whole play
        ldy #0
        lda #<vfetch
        sta vstep+1
pre:    bit KBD
        bpl @p
        jmp quitk
@p:     POLL
        lda wp+1
        cmp #RING+PREFILL
        bne pre
p20:    lda VB+V_T1CL           ; (the timer ran during the prefill)
        jmp pass

; ---- the pass ----
; The wait: poll the serial card; if VIA 1's flag is already up (the pass ran over), go
; at once, counting it late (15 cycles from here to go), so a late pass costs little more
; than its work and a light pass after it catches up. Else, while VIA 2's count to the
; sample is THR or more (and VIA 1's flag still down: the time may come between the two
; reads), poll again; then watch VIA 1's flag closely, so the sample is at most 6 cycles
; late. A pass that gets here just before its time is at most 6 cycles worse off than
; one just after. A turn of the loop with a byte (43 cycles) is longer than the window
; (THR less VIA 2's 4 cycles' lag), so now and then it steps over it and the sample is up to
; 28 cycles late, counted; a wider window would leave the serial card alone for too long.
pass:   POLL
p38:    bit VB+V_IFR            ; T1 is bit 6
        bvs golate
pw:
p21:    lda VB+VIA2+V_T1CL
        cmp #THR
        bcc tight
p22:    bit VB+V_IFR
        bvs golate              ; (the time came just now)
        POLL
        jmp pw
golate: inc lz
        bne go
        inc lz+1
        bne go
        inc lz+2
        bne go                  ; (always, short of 16 million)
tight:
p23:    bit VB+V_IFR
        bvc tight
go:
        lda lev1
p24:    sta VB+V_ORA            ; the first level: to the channel still selected
        lda #AY_WRITE
p25:    sta VB+V_ORB
p26:    stx VB+V_ORB
p27:    lda VB+V_T1CL           ; clears VIA 1's flag
        POLL                    ; poll 1
        lda reg                 ; then the other channel gets the second one, 47 cycles after the
                                ; first, or 60-78 if poll 1 found a byte
p39:    sta VB+V_ORA
        lda #AY_LATCH
p40:    sta VB+V_ORB
p41:    stx VB+V_ORB
        lda lev2
p42:    sta VB+V_ORA
        lda #AY_WRITE
p43:    sta VB+V_ORB
p44:    stx VB+V_ORB
        RD                      ; the next sample: 28 cycles
        tax
        lda LEVEL1,x
        sta lev1
        lda LEVEL2,x
        sta lev2
        ldx #AY_INACTIVE
pp2:    POLL                    ; poll 2
        lda reg                 ; and the channels change turns
        eor #1
        sta reg
vstep:  jmp vfetch              ; the picture step: its low byte is the state

; A = register, X = value, left AY (set-up only)
ayset:
p28:    sta VB+V_ORA
        lda #AY_LATCH
p29:    sta VB+V_ORB
        lda #AY_INACTIVE
p30:    sta VB+V_ORB
p31:    stx VB+V_ORA
        lda #AY_WRITE
p32:    sta VB+V_ORB
        lda #AY_INACTIVE
p33:    sta VB+V_ORB
        rts

quitk:  bit KBDSTRB
        lda #2
        bne quit2
quit:   lda #1
quit2:  sta status
        lda #AY_RESET           ; both AYs silent
p34:    sta VB+V_ORB
p35:    sta VB+VIA2+V_ORB
        lda #AY_INACTIVE
p36:    sta VB+V_ORB
p37:    sta VB+VIA2+V_ORB
        lda lz
        sta late
        lda lz+1
        sta late+1
        lda lz+2
        sta late+2
; Before going back to the receiver, swallow whatever is still coming (stopped by a key,
; the rest of the stream is on its way; after Ctrl-C, the end of the stopper) until the
; line has been quiet for about 0.3 s (DRAIN x 256 turns of 14 cycles), so none of it
; reaches the receiver as a command.
drain:  ldy #DRAIN
        ldx #0
@d:     lda ACIA_S
        and #8
        beq @n
        lda ACIA_D
        jmp drain
@n:     dex
        bne @d
        dey
        bne @d
        clc
        rts

ptab:   .word p01+2, p02+2, p03+2, p04+2, p05+2, p06+2, p07+2, p08+2, p09+2, p10+2
        .word p11+2, p12+2, p13+2, p14+2, p15+2, p16+2, p17+2, p18+2, p19+2, p20+2
        .word p21+2, p22+2, p23+2, p24+2, p25+2, p26+2, p27+2, p28+2, p29+2, p30+2
        .word p31+2, p32+2, p33+2, p34+2, p35+2, p36+2, p37+2, p38+2, p39+2, p40+2
        .word p41+2, p42+2, p43+2, p44+2
ptabn   = * - ptab

; ---- picture steps: every state on this page (an op byte, or the state a step leaves
; for the next pass, is its handler's low byte: the build checks they are all here).
; Each takes at most one ring byte and at most 37 cycles (page changes aside).
        .segment "VOPS"

.macro  NEXT state
        lda #<state
        sta vstep+1
        jmp pass
.endmacro

vfetch: bit KBD
        bpl @f
        jmp quitk
@f:     RD
        sta vstep+1
        jmp pass
op_nop: jmp nextf                ; (the rare ops share the tail: 3 cycles more)
op_show1:
        bit PAGE1
        jmp nextf
op_show2:
        bit PAGE2
        jmp nextf
op_end: jmp quit
op_wait:
        RD
        sta cnt
        NEXT s_wait
s_wait: dec cnt
        bne @w
        NEXT vfetch
@w:     jmp pass
op_at:  RD
        sta sp
        NEXT s_at2
s_at2:  RD
        sta sp+1
        NEXT vfetch
op_copy:
        RD
        sta cnt
        NEXT s_copy
s_copy: RD
        jmp store               ; (store follows the states, off this page)
op_fill:
        RD
        sta cnt
        NEXT s_fillv
s_fillv:
        RD
        sta fval
        NEXT s_fill
s_fill: lda fval
        jmp store
op_put:                         ; PUT n, then n pairs: d (bytes to move on), v (the byte)
        RD
        sta cnt
        NEXT s_pd
s_pd:   RD                     ; 30 cycles (41-46 at a page change)
        clc
        adc sp
        sta sp
        bcc @k
        inc sp+1
@k:     NEXT s_pv
s_pv:   RD                     ; 33 cycles (or 35)
        sta (sp-4,x)              ; (PUT stores in place: the pointer stays on the byte)
        lda #<s_pd
        sta vstep+1
        dec cnt
        bne @k
        NEXT vfetch
@k:     jmp pass
op_skip:
        jmp b_skip              ; (rare: its body follows the page)
vlast:                          ; (states end here)

nextf:  NEXT vfetch
b_skip: RD
        clc
        adc sp
        sta sp
        bcc @k
        inc sp+1
@k:     NEXT vfetch

store:  sta (sp-4,x)            ; 38 cycles from s_copy, 32 from s_fill
        inc sp
        bne @s
        inc sp+1
@s:     dec cnt
        bne @k
        NEXT vfetch
@k:     jmp pass
rpage:  pha                     ; (keeps A)
        POLL
        inc rp+1
        bit rp+1
        bvc @r
        asl rp+1
@r:     pla
        rts

        .assert >vlast = >vfetch, error, "picture step states must all be on one page"
        .assert >(vlast-1) = >vfetch, error, "picture step states must all be on one page"
        .export op_nop, op_wait, op_at, op_copy, op_fill, op_skip, op_show1, op_show2, op_end, op_put
        .export vfetch, pass, late, status, vstep, go, tight, golate
        .export s_wait, s_at2, s_copy, s_fillv, s_fill, s_pd, s_pv   ; (for the tests' profiles)
vend:
