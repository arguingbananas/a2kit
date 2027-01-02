; say.s - a2kit robot speech: plays sounds on the SSI-263 speech chip of a Mockingboard
;
; Uploaded to $0C00 and called by the receiver, with the sounds after it at
; $0D00 (tools/speech.py makes them). Each sound is 5 bytes, what goes into the
; chip's registers 0-4; the last one has bit 7 of register 3's byte set, which
; switches the chip off.
;
; The chip is at $Cn40-$Cn44. When a sound is over its A/!R line goes low, which
; sets bit 1 (CA1) of the interrupt flags in the VIA at $Cn80. They are read here,
; and no interrupt is used.
;
; A key stops it. So does a chip that never answers (there is none in that slot).
; Returns with carry clear, so the receiver listens again.
;
; Build: ca65 -I runtime runtime/say.s -o say.o
;        ld65 -C runtime/say.cfg say.o -o say.bin

ptr     = $06                   ; 2 bytes: the sound
chip    = $08                   ; 2 bytes: $Cn40
via     = $0A                   ; 2 bytes: $Cn80
wait    = $0C                   ; 2 bytes: time left for an answer

KBD     = $C000
KBDSTRB = $C010

V_DDRA  = $03                   ; VIA registers
V_PCR   = $0C
V_IFR   = $0D
CA1     = $02

DURPHON = 0                     ; speech chip registers
CTRLAMP = 3

ENDED   = 1                     ; how it ended
KEY     = 2
NOCHIP  = 3

SOUNDS  = $0D00

        .segment "CODE"
        .org $0C00

        jmp start
slot:   .byte 4                 ; $0C03: the Mockingboard's slot, set by the computer
status: .byte 0                 ; $0C04: 0 playing, then ENDED, KEY or NOCHIP

start:  php
        sei
        cld
        lda slot
        ora #$C0
        sta chip+1
        sta via+1
        lda #$40
        sta chip
        asl a
        sta via
        lda #<SOUNDS
        sta ptr
        lda #>SOUNDS
        sta ptr+1
        lda #0
        sta status
        sta KBDSTRB             ; forget an earlier key
        ; Is a VIA there? An empty slot gives whatever the screen is being drawn from, another
        ; card its program: neither gives back two different values just written.
        ldy #V_DDRA
        lda #$55
        sta (via),y
        cmp (via),y
        bne @none
        asl a                   ; $AA
        sta (via),y
        cmp (via),y
        beq @via
@none:  ldx #NOCHIP
        stx status
        plp
        clc
        rts
@via:   lda #0
        sta (via),y             ; port A: inputs, as after a reset
        ldy #V_PCR
        sta (via),y             ; CA1: the flag comes when the line goes low
        ; The chip takes its way of working from register 0's top bits as register 3's
        ; bit 7 goes from 1 to 0: 3 = the pitch glides, and the A/!R line is on.
        ldy #CTRLAMP
        lda #$80
        sta (chip),y
        ldy #DURPHON
        lda #$C0
        sta (chip),y

next:   ldy #CTRLAMP
        lda (ptr),y
        bmi off                 ; the last one
        ldy #V_IFR
        lda #CA1
        sta (via),y             ; clear the flag
        ldy #4                  ; registers 4 to 0: writing 0 starts the sound
@reg:   lda (ptr),y
        sta (chip),y
        dey
        bpl @reg
        lda ptr
        clc
        adc #5
        sta ptr
        bcc @timer
        inc ptr+1
@timer: lda #0                  ; 32 x 256 turns of 23 cycles: 0.18 s, and no sound
        sta wait                ; is longer than 65 ms
        lda #32
        sta wait+1
        ldy #V_IFR
ready:  lda (via),y
        and #CA1
        bne next
        lda KBD
        bmi key
        dec wait
        bne ready
        dec wait+1
        bne ready
        ldx #NOCHIP
        bne finish              ; (always)
key:    bit KBDSTRB
        ldx #KEY
        bne finish              ; (always)
off:    ldx #ENDED
finish: stx status
        ldy #CTRLAMP
        lda #$80
        sta (chip),y            ; off
        plp
        clc
        rts

        .assert * <= SOUNDS, error, "say.s runs into its sounds"
