; Four contiguous 16-byte tracks, low to high priority.
; +0 cursor (zero = inactive), +2 delay, +3..13 register bytes.
; Tone triples are latch, high data, attenuation. Noise is control, attenuation.
        ifdef PHASE5
TRACKS  equ $80
OUTPUT  equ AUDIO_OUTPUT
MIX     equ $d0
NOISE_OWNER equ $dc
        else
TRACKS  equ $50
OUTPUT  equ $90
MIX     equ $a0
NOISE_OWNER equ $ac
        endc

; A = cue, X = track. Replacing a track does not touch physical registers.
start_track
        ifdef PHASE5
        inc AUDIO_DIRTY
        endc
        cmpa #23
        bhs release
        lsla
        ldy #dispatch
        ldd a,y
        std ,x
        clr 2,x
        ifdef PHASE5
        ldd #$8100
        std 3,x
        ldd #$9fa1
        std 5,x
        ldd #$00bf
        std 7,x
        ldd #$c100
        std 9,x
        ldd #$dfe0
        std 11,x
        lda #$ff
        sta 13,x
        else
        ldy #initial
        leau 3,x
init_voice
        lda ,y+
        sta ,u+
        cmpy #initial+11
        blo init_voice
        endc
        rts
release
        clr ,x
        clr 1,x
        rts
initial fcb $81,0,$9f,$a1,0,$bf,$c1,0,$df,$e0,$ff
        include "dispatch.inc"

audio_step
        ldx #TRACKS
advance
        ldu ,x
        beq next
        tst 2,x
        beq decode_begin
        dec 2,x
        bne next
decode_begin
        ifdef PHASE5
        inc AUDIO_DIRTY
        endc
decode
        lda ,u+
        beq ended
        bpl delay
        suba #128
        beq wrap
        ldb ,u+
        leay 2,x
        stb a,y
        bra decode
wrap
        ldu ,u
        bra decode
delay
        sta 2,x
        stu ,x
        bra next
ended
        bsr release
next
        leax 16,x
        cmpx #OUTPUT
        blo advance

; Start with programmed frequencies, silence unclaimed voices. Higher
; tracks overwrite lower claims. A variable noise clock reserves tone 2.
        ifdef PHASE5
        tst AUDIO_DIRTY
        bne changed
        rts
changed
        ldd OUTPUT
        std MIX
        ldd OUTPUT+3
        std MIX+3
        ldd OUTPUT+6
        std MIX+6
        lda OUTPUT+9
        sta MIX+9
        else
        ldx #OUTPUT
        ldy #MIX
retain
        lda ,x+
        sta ,y+
        cmpy #MIX+11
        blo retain
        endc
        lda #$9f
        sta MIX+2
        lda #$bf
        sta MIX+5
        lda #$df
        sta MIX+8
        lda #$ff
        sta MIX+10
        clr NOISE_OWNER
        ldx #TRACKS
claim
        tst ,x
        beq claimed
        lda 13,x
        cmpa #$ff
        beq tones
        ldd 12,x
        std MIX+9
        clr NOISE_OWNER
        anda #3
        cmpa #3
        bne tones
        tfr x,d
        stb NOISE_OWNER
tones
        leax 3,x
        ldy #MIX
tone
        lda 2,x
        anda #15
        cmpa #15
        beq skip
        ldd ,x
        std ,y
        lda 2,x
        sta 2,y
skip
        leax 3,x
        leay 3,y
        cmpy #MIX+9
        blo tone
        leax -12,x
claimed
        leax 16,x
        cmpx #OUTPUT
        blo claim
        ldb NOISE_OWNER
        beq program
        clra
        tfr d,x
        leay 16,x
check_clock
        cmpy #OUTPUT
        bhs own_clock
        tst ,y
        beq higher
        lda 11,y
        cmpa #$df
        bne lose_noise
higher
        leay 16,y
        bra check_clock
lose_noise
        lda #$ff
        sta MIX+10
        lda OUTPUT+9
        sta MIX+9
        bra program
own_clock
        ldd 9,x
        std MIX+6
        lda 11,x
        sta MIX+8
program
        ifdef PHASE6
        tst P6_SOUND_OFF
        beq p6_mix
        rts
p6_mix
        lda #4
        suba P6_OPTIONS+5
        beq p6_program
        lsla
        lsla
        ldx #MIX+2
p6_volume
        pshs a
        ldb ,x
        andb #15
        addb ,s+
        cmpb #15
        blo p6_level
        ldb #15
p6_level
        pshs a
        lda ,x
        anda #$f0
        pshs b
        ora ,s+
        sta ,x
        puls a
        cmpx #MIX+10
        beq p6_program
        leax 3,x
        cmpx #MIX+11
        blo p6_volume
        leax -1,x
        bra p6_volume
        endc
p6_program
        ldx #MIX
        ldy #OUTPUT
send_tone
        ldd ,x
        cmpd ,y
        beq volume
        sta ,y
        bsr write
        cmpb 1,y
        beq volume
        stb 1,y
        tfr b,a
        bsr write
volume
        lda 2,x
        cmpa 2,y
        beq unchanged
        sta 2,y
        bsr write
unchanged
        leax 3,x
        leay 3,y
        cmpx #MIX+9
        blo send_tone
send_noise
        lda ,x+
        cmpa ,y
        beq same
        sta ,y
        bsr write
same
        leay 1,y
        cmpx #MIX+11
        blo send_noise
        rts
write
        sta GMC_PSG
        nop
        nop
        nop
        nop
        rts
