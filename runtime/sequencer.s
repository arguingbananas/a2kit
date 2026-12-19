; sequencer.s - a2kit scene sequencer and speaker audio player
;
; Walks a scene table at $0B00 (6 bytes per scene, op 0 ends it):
;
;   op 1 SHOW  a=page (1 = $2000, 2 = $4000)      show that HGR page
;   op 2 PLAY  b=start page hi, c=number of pages  play 4-bit audio
;   op 3 WAIT  a=ticks lo, b=ticks hi              wait (1 tick = 0.1 s)
;   op 4 LOAD  a=page hi ($20/$40), b/c=source     unpack a stored picture
;                                                  into that page (unpack.bin)
;   op 5 PLAYMB a=slot, b=start page hi, c=pages   play 4-bit audio on a
;                                                  Mockingboard (mbplay.bin)
;   op 0 END
;
; Any key stops the show between scenes (audio can't be interrupted: it's
; cycle-timed). Memory map: unpacker $0300, table $0B00, this code $0C00-$0DFF,
; Mockingboard player $1900-$1AFF (only for shows that use it), HGR pages $2000/$4000, audio data and packed pictures from $6000 (page
; aligned); audio can carry on into a language card from $D000 (see splay in
; speaker.inc). A show's third and later pictures are stored packed and
; unpacked by LOAD into the page that isn't on screen, just before their SHOW.
;
; Interrupts are off and decimal mode is cleared while it runs; both are
; restored afterwards. Runs at the normal 1.02 MHz only: the sound and the
; waits are timed by counting cycles.
;
; Build: ca65 -I runtime runtime/sequencer.s -o sequencer.o
;        ld65 -C runtime/sequencer.cfg sequencer.o -o sequencer.bin

SPKR    = $C030
KBD     = $C000
KBDSTRB = $C010
TXTCLR  = $C050
TXTSET  = $C051
MIXCLR  = $C052
LOWSCR  = $C054
HISCR   = $C055
HIRES   = $C057

table   = $0B00

OP_END  = 0
OP_SHOW = 1
OP_PLAY = 2
OP_WAIT = 3
OP_LOAD = 4
OP_PLAYMB = 5

unpack  = $0300                 ; unpack.bin: jmp start, then source and destination
mbplay  = $1900                 ; mbplay.bin: A = slot; aptr, apages as for splay

aptr    = $06                   ; 2 bytes: audio read pointer (low byte = 0)
atmp    = $08
atmp2   = $09
apages  = $EB
idx     = $EC                   ; offset into scene table
tk      = $ED                   ; 2 bytes: wait ticks left

        .segment "CODE"

start:
        php                     ; keep the caller's interrupt state
        sei                     ; the audio player is cycle-timed
        cld                     ; binary arithmetic (plp restores the caller's mode)
        lda #0
        sta idx
next:   ldy idx
        lda table,y
        beq done
        cmp #OP_SHOW
        beq do_show
        cmp #OP_PLAY
        beq do_play
        cmp #OP_WAIT
        beq do_wait
        cmp #OP_LOAD
        beq do_load
        cmp #OP_PLAYMB
        beq do_playmb
done:   bit LOWSCR              ; page 1: PAGE2 also switches the TEXT screen to
        bit TXTSET              ; page 2 ($0800, our own code), so reset it first
        plp
        rts

do_show:
        bit TXTCLR
        bit MIXCLR
        bit HIRES
        lda table+1,y
        cmp #2
        beq @p2
        bit LOWSCR
        jmp adv
@p2:    bit HISCR
        jmp adv

do_play:
        lda #0
        sta aptr
        lda table+2,y
        sta aptr+1
        lda table+3,y
        sta apages
        beq @none               ; no pages: splay would play 256 (all of memory)
        jsr splay
@none:  jmp adv

do_playmb:
        lda #0
        sta aptr
        lda table+2,y
        sta aptr+1
        lda table+3,y
        sta apages
        beq @none
        lda table+1,y           ; the slot
        jsr mbplay              ; uses A, X, Y and $06-$0B; idx is safe
@none:  jmp adv

do_load:
        lda table+2,y           ; source
        sta unpack+3
        lda table+3,y
        sta unpack+4
        lda #0                  ; destination: the page
        sta unpack+5
        lda table+1,y
        sta unpack+6
        jsr unpack              ; uses $06-$0D, A, X and Y; idx is safe
        jmp adv

do_wait:
        lda table+1,y
        sta tk
        lda table+2,y
        sta tk+1
@tick:  lda tk
        ora tk+1
        beq adv
        jsr tickdly
        bcs key
        lda tk
        bne @dec
        dec tk+1
@dec:   dec tk
        jmp @tick

adv:    lda idx
        clc
        adc #6
        sta idx
        lda KBD
        bmi key
        jmp next
key:    bit KBDSTRB
        jmp done

; ~0.1 s (79 * 1286 cycles); carry set if a key was pressed
tickdly:
        lda KBD
        bmi @key
        ldy #79
@o:     ldx #0
@i:     dex
        bne @i
        dey
        bne @o
        clc
        rts
@key:   sec
        rts

        .include "speaker.inc"
