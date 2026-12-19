; mbvideo.s - a2kit Mockingboard music inside the video stream
;
; The video player (video.s) calls this for two ops, so music plays under the
; picture with no pause: the computer sends a tick's AY register changes at the
; moment they are due, between the picture's ops (stream.py plans where).
;
;   $7F s c          with c = s xor $1E: set up the Mockingboard in slot s
;                    (1-7) and silence it; the computer then stays quiet for
;                    a moment (MBINIT_QUIET in tools/a2hdr.py)
;   $7F n c, 2n bytes  with c = n xor $4B: n register writes (1-126), each two
;                    data bytes: r = reg * 2 + (value and 1), v = value / 2.
;                    Both AY chips get every write, so a one-chip tune plays
;                    on both sides
;
; Both bytes are under $80, like all of the stream's data; a control byte where
; one belongs ends the op (video.s then treats it as lost sync). A register
; number over 15 selects nothing in the AY (its upper address bits must be 0),
; so even a damaged byte can only change the music. Each byte's work finishes
; well inside the time the next one takes to arrive (88.6 cycles at 115200:
; the register is latched after r, the value written after v).
;
; Each VIA's port A carries the AY's data bus, port B bits 0-2 its BC1, BDIR and
; /RESET lines: 4 = inactive, 7 = latch address, 6 = write, 0 = reset. VIA 1
; (left AY) is at $Cn00, VIA 2 (right AY) at $Cn80. The slot is patched into
; the stores below by init, so the writes need no index or pointer.
;
; Entry points (uploaded by stream --install when a clip has music):
;   $1B00 init:   A = slot. Carry set if the slot is 0. Uses A, X, Y.
;   $1B03 writes: A = n, X = the serial card's slot * 16. Carry clear when
;                 all n were written; set, with A = the control byte, if one
;                 turned up instead. A key press ends it the same way (A = $80),
;                 and video.s then sees the key itself. Uses A, Y.
;   $1B06 quiet:  reset both AYs (every register 0: silent). Uses A.
;   $1B09         the bytes "MV", which video.s checks before calling init.
;
; Build: ca65 -I runtime runtime/mbvideo.s -o mbvideo.o
;        ld65 -C runtime/mbvideo.cfg mbvideo.o -o mbvideo.bin

ACIA_DATA = $C088
ACIA_STAT = $C089
KBD     = $C000

V_ORB   = $00                   ; VIA registers
V_ORA   = $01
V_DDRB  = $02
V_DDRA  = $03
VIA2    = $80

AY_INACTIVE = 4
AY_LATCH    = 7
AY_WRITE    = 6
AY_RESET    = 0

        .segment "CODE"
base:
        jmp init
        jmp writes
        jmp quiet
        .byte "MV"

; one pair after another; the carry carries the value's low bit from r to v
; (getb leaves it alone)
writes: tay
        beq wdone
wpair:  jsr getb                ; r
        bmi wctl
        lsr a                   ; carry = the value's low bit, A = the register
w1:     sta $C000+V_ORA
w2:     sta $C000+VIA2+V_ORA
        lda #AY_LATCH
w3:     sta $C000+V_ORB
w4:     sta $C000+VIA2+V_ORB
        lda #AY_INACTIVE
w5:     sta $C000+V_ORB
w6:     sta $C000+VIA2+V_ORB
        jsr getb                ; v
        bmi wctl
        rol a                   ; the value
w7:     sta $C000+V_ORA
w8:     sta $C000+VIA2+V_ORA
        lda #AY_WRITE
w9:     sta $C000+V_ORB
w10:    sta $C000+VIA2+V_ORB
        lda #AY_INACTIVE
w11:    sta $C000+V_ORB
w12:    sta $C000+VIA2+V_ORB
        dey
        bne wpair
wdone:  clc
        rts
wctl:   sec
        rts

getb:   lda KBD
        bmi @key
        lda ACIA_STAT,x
        and #$08
        beq getb
        lda ACIA_DATA,x
        rts
@key:   pla                     ; drop getb's return address: back to the caller
        pla                     ; of writes, as if a control byte came
        lda #$80
        sec
        rts

init:   and #7
        bne @slot
        sec
        rts
@slot:  ora #$C0
        ldy #NPATCH-1
@p:     ldx patch,y
        sta base,x
        dey
        bpl @p
        lda #$FF                ; port A: all outputs
i1:     sta $C000+V_DDRA
i2:     sta $C000+VIA2+V_DDRA
        lda #$07                ; port B: the AY's three control lines
i3:     sta $C000+V_DDRB
i4:     sta $C000+VIA2+V_DDRB
        jsr quiet
        clc
        rts

quiet:  lda #AY_RESET
q1:     sta $C000+V_ORB
q2:     sta $C000+VIA2+V_ORB
        lda #AY_INACTIVE
q3:     sta $C000+V_ORB
q4:     sta $C000+VIA2+V_ORB
        rts

; where each store's address high byte is, from base
patch:  .byte <(w1+2-base), <(w2+2-base), <(w3+2-base), <(w4+2-base)
        .byte <(w5+2-base), <(w6+2-base), <(w7+2-base), <(w8+2-base)
        .byte <(w9+2-base), <(w10+2-base), <(w11+2-base), <(w12+2-base)
        .byte <(i1+2-base), <(i2+2-base), <(i3+2-base), <(i4+2-base)
        .byte <(q1+2-base), <(q2+2-base), <(q3+2-base), <(q4+2-base)
NPATCH = * - patch
        .assert * - base <= $100, error, "mbvideo must fit one page"
