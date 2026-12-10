; PIA1 controls: preserve every bit except DDR/data select bit 2.
input_init
        lda PIA_CRA
        anda #$FB
        sta PIA_CRA
        clr $FF00
        ora #4
        sta PIA_CRA
        lda PIA_CRB
        anda #$FB
        sta PIA_CRB
        ldb #$FF
        stb $FF02
        ora #4
        sta PIA_CRB
        stb $FF02
        rts
input_scan
        clr INPUT_PHYSICAL
        lda #1
        sta INPUT_BIT
        ldx #PHASE2_INPUT_TABLE
input_key
        lda ,x+
        sta $FF02
        lda $FF00
        anda ,x+
        bne input_up
        lda INPUT_BIT
        ora INPUT_PHYSICAL
        sta INPUT_PHYSICAL
input_up
        lsl INPUT_BIT
        cmpx #PHASE2_INPUT_TABLE+PHASE2_INPUT_COUNT*2
        blo input_key
        lda #$FF
        sta $FF02
        ; Number row PA4: 1,2,3 use PB1,PB2,PB3, independently of A/S/D.
        lda #$FD
        sta $FF02
        lda $FF00
        bita #$10
        bne input_speed_two
        clr SCROLL_SPEED_OPT
input_speed_two
        lda #$FB
        sta $FF02
        lda $FF00
        bita #$10
        bne input_speed_three
        lda #1
        sta SCROLL_SPEED_OPT
input_speed_three
        lda #$F7
        sta $FF02
        lda $FF00
        bita #$10
        bne input_speed_done
        lda #2
        sta SCROLL_SPEED_OPT
input_speed_done
        lda #$FF
        sta $FF02
        lda INPUT_PHYSICAL
        tst INPUT_OVERRIDE_EN
        beq input_latch
        lda INPUT_OVERRIDE_VAL
input_latch
        anda #$1F
        tfr a,b
        eora INPUT_HELD
        stb INPUT_HELD
        anda INPUT_HELD
        sta INPUT_EDGE
        anda #$1C
        ora INPUT_ACTION_PENDING
        sta INPUT_ACTION_PENDING
        rts
        include "phase2_input.inc"
