; mbplay.s - a2kit Mockingboard sound player
;
; Plays the same 4-bit samples as the speaker player (two per byte, high nibble
; first, page aligned, one every 128 cycles: about 7972 a second), but each
; sample is an AY-3-8910 volume level (0-15) instead of a click width. Both AY
; chips play channel A with tone and noise off, so the volume register is the
; output level: the same sound comes from both sides.
;
; Called by the sequencer (op 5, PLAYMB): A = the Mockingboard's slot (1-7; 0 plays nothing),
; aptr = the first page of sound (low byte 0), apages = how many pages (1-255).
; Sound in main RAM carries on at $D000 in a language card, as in speaker.inc.
; Leaves both AYs silent (mixer off, volumes 0). Interrupts must be off (the
; sequencer switches them off); the timing is counted in cycles.
;
; Each VIA's port A carries the AY's data bus, port B bits 0-2 its BC1, BDIR and
; /RESET lines: 4 = inactive, 7 = latch address, 6 = write, 0 = reset. VIA 1
; (left AY) is at $Cn00, VIA 2 (right AY) at $Cn80.
;
; Build: ca65 -I runtime runtime/mbplay.s -o mbplay.o
;        ld65 -C runtime/mbplay.cfg mbplay.o -o mbplay.bin

aptr    = $06                   ; 2 bytes: sound read pointer (low byte = 0)
atmp    = $08
vp      = $0A                   ; 2 bytes: $Cn00, the slot's first VIA
apages  = $EB

V_ORB     = $00                   ; VIA registers
V_ORA     = $01
V_DDRB    = $02
V_DDRA    = $03
VIA2    = $80

AY_INACTIVE = 4
AY_LATCH    = 7
AY_WRITE    = 6
AY_RESET    = 0

LC_RAM  = $C080                 ; read card RAM, bank 2; no writes
LC_ROM  = $C082                 ; read ROM; no writes

; ---------------------------------------------------------------------------
; The player: everything on this page is cycle counted and its branches never
; cross a page. The VIA addresses below are written for slot 4; start puts the
; real slot in their high bytes (the table at vias). Do not edit without
; re-running tools/test_mockingboard.py.
; ---------------------------------------------------------------------------
        .segment "PLAYER"

entry:  jmp start

; Each sample's volume reaches both AYs 24 cycles into its 128-cycle period, so
; the samples are exactly 128 cycles apart, with 12 more at each page change,
; as in speaker.inc. X holds AY_WRITE throughout.
play:   ldy #0
pbyte:
        ; ---- high nibble ----
        lda (aptr),y            ; 5
        sta atmp                ; 3
        lsr a                   ; 2
        lsr a                   ; 2
        lsr a                   ; 2
        lsr a                   ; 2
v1:     sta $C400+V_ORA           ; 4   the level, to both AYs' data buses
v2:     sta $C400+VIA2+V_ORA      ; 4
v3:     stx $C400+V_ORB           ; 4   write it (cycle 24)
v4:     stx $C400+VIA2+V_ORB      ; 4
        lda #AY_INACTIVE        ; 2
v5:     sta $C400+V_ORB           ; 4
v6:     sta $C400+VIA2+V_ORB      ; 4   = 42
        lda #16                 ; 2
        sec                     ; 2
pd1:    sbc #1                  ; 16 x 5 - 1 = 79
        bne pd1
        bit atmp                ; 3   = 128
        ; ---- low nibble ----
        lda atmp                ; 3
        and #$0F                ; 2
        nop                     ; 8 + 3: the write lands 24 cycles in, as above
        nop
        nop
        nop
        bit atmp
v7:     sta $C400+V_ORA           ; 4
v8:     sta $C400+VIA2+V_ORA      ; 4
v9:     stx $C400+V_ORB           ; 4   write it (cycle 24)
v10:    stx $C400+VIA2+V_ORB      ; 4
        lda #AY_INACTIVE        ; 2
v11:    sta $C400+V_ORB           ; 4
v12:    sta $C400+VIA2+V_ORB      ; 4   = 42
        lda #15                 ; 2
        sec                     ; 2
pd2:    sbc #1                  ; 15 x 5 - 1 = 74
        bne pd2
        bit atmp                ; 3   = 123
        iny                     ; 2
        bne pbyte               ; 3 (2 at the end of each page) = 128
        inc aptr+1              ; 5
        dec apages              ; 5
        bne pbyte               ; 3: 12 more than a sample in the page
        rts

; where the high byte of each VIA address above is
vias:   .byte <(v1+2), <(v2+2), <(v3+2), <(v4+2), <(v5+2), <(v6+2)
        .byte <(v7+2), <(v8+2), <(v9+2), <(v10+2), <(v11+2), <(v12+2)
NVIAS = * - vias

        .segment "CODE"

start:  and #7
        bne @slot
        rts                     ; slot 0 has no card (and $C000 is the keyboard and switches)
@slot:  ora #$C0                ; $Cn
        sta vp+1
        ldx #NVIAS-1
@patch: ldy vias,x
        sta entry & $FF00,y
        dex
        bpl @patch
        lda #0
        sta vp
        ; both AYs: port A all outputs, port B's three control lines outputs
        lda #$FF
        ldy #V_DDRA
        jsr both
        lda #$07
        ldy #V_DDRB
        jsr both
        lda #AY_RESET           ; reset: every register 0
        jsr orb
        lda #AY_INACTIVE
        jsr orb
        ldx #7                  ; mixer: tone and noise off on every channel
        lda #$3F
        jsr wreg
        lda #8                  ; latch channel A's volume and leave it latched
        ldy #V_ORA
        jsr both
        lda #AY_LATCH
        jsr orb
        lda #AY_INACTIVE
        jsr orb
        ldx #AY_WRITE
        jsr splay
        ldx #8                  ; silence
        lda #0
        jmp wreg

; write A to register X on both AYs
wreg:   pha
        txa
        ldy #V_ORA
        jsr both
        lda #AY_LATCH
        jsr orb
        lda #AY_INACTIVE
        jsr orb
        pla
        ldy #V_ORA
        jsr both
        lda #AY_WRITE
        jsr orb
        lda #AY_INACTIVE
orb:    ldy #V_ORB
; store A in register Y of both VIAs
both:   sta (vp),y
        pha
        tya
        ora #VIA2
        tay
        pla
        sta (vp),y
        rts

; Play apages pages from aptr, wherever they are: main RAM up to $BFFF, then
; bank 2 of a language card from $D000 (the same hop as splay in speaker.inc).
splay:  lda aptr+1
        cmp #$C0
        bne @chk
        lda #$D0
        sta aptr+1
@chk:   cmp #$C0
        bcs @card
        clc
        adc apages
        cmp #$C1
        bcc @main
        sbc #$C0                ; (carry is set) A = pages past $C000
        pha
        eor #$FF
        sec
        adc apages              ; pages below $C000
        sta apages
        jsr play
        lda #$D0
        sta aptr+1
        pla
        sta apages
@card:  bit LC_RAM
        jsr play
        bit LC_ROM
        rts
@main:  jmp play
