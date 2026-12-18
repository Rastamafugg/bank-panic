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
        ifdef PHASE3
        ; A complete input override owns this sample. Do not poll physical
        ; option keys or the PIA matrix before replacing their result.
        tst INPUT_OVERRIDE_EN
        beq input_physical_scan
        lda #$FF
        sta $FF02
        lda INPUT_OVERRIDE_VAL
        lbra input_latch
input_physical_scan
        endc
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
        ifdef PHASE3
        ; E: PB5/PA0. Physical option input is disabled by test override.
        tst INPUT_OVERRIDE_EN
        bne input_easy_done
        lda #$DF
        sta $FF02
        lda $FF00
        bita #$01
        bne input_easy_up
        tst INPUT_EASY_HELD
        bne input_easy_done
        inc INPUT_EASY_HELD
        lda EASY_MODE_OPT
        eora #1
        sta EASY_MODE_OPT
        bra input_easy_done
input_easy_up
        clr INPUT_EASY_HELD
input_easy_done
        lda #$FF
        sta $FF02
        ; Enter: PB0/PA6. Space: PB7/PA3, either starts a new game.
        lda #$FE
        sta $FF02
        lda $FF00
        bita #$40
        beq input_start_down
        lda #$7F
        sta $FF02
        lda $FF00
        bita #$08
        bne input_start_up
input_start_down
        lda INPUT_PHYSICAL
        ora #$20
        sta INPUT_PHYSICAL
input_start_up
        lda #$FF
        sta $FF02
        endc
        ifdef PHASE6
        tst P6_CARD
        bne p6_arrows
        tst P6_OPTIONS+6
        lbeq p6_no_arrows
        tst P6_DEMO
        lbne p6_no_arrows
        ; Left X uses the cartridge audio selector position (CA2 low,
        ; CB2 high). Never switch the audio mux during analog sampling.
        lda $ff21
        pshs a
        anda #$fb
        sta $ff21
        ldb #$fc
        stb $ff20
        ora #4
        sta $ff21
        lda $ff20
        pshs a
        anda #3
        ora #80
        sta $ff20
        ldb #1
        tst $ff00
        bpl p6_axis
        adda #96
        sta $ff20
        ldb #2
        tst $ff00
        bmi p6_axis
        clrb
p6_axis
        puls a
        sta $ff20
        puls a
        sta $ff21
        lda $ff00
        bita #2
        bne p6_joy
        lda #8
        tstb
        beq p6_fire
        cmpb #1
        bne p6_fire_right
        lda #4
        bra p6_fire
p6_fire_right
        lda #16
p6_fire
        tfr a,b
p6_joy
        stb INPUT_PHYSICAL
        bra p6_no_arrows
p6_arrows
        lda #$F7
        sta $FF02
        lda $FF00
        bita #8
        bne p6_down
        lda INPUT_PHYSICAL
        ora #64
        sta INPUT_PHYSICAL
p6_down
        lda #$EF
        sta $FF02
        lda $FF00
        bita #8
        bne p6_keys_done
        lda INPUT_PHYSICAL
        ora #128
        sta INPUT_PHYSICAL
p6_keys_done
        lda #255
        sta $FF02
p6_no_arrows
        endc
        lda INPUT_PHYSICAL
        tst INPUT_OVERRIDE_EN
        beq input_latch
        lda INPUT_OVERRIDE_VAL
input_latch
        ifdef PHASE3
        ifndef PHASE6
        anda #$3F
        endc
        else
        anda #$1F
        endc
        tfr a,b
        eora INPUT_HELD
        stb INPUT_HELD
        anda INPUT_HELD
        sta INPUT_EDGE
        ifdef PHASE3
        anda #3
        beq input_no_move_edge
        sta INPUT_MOVE_PENDING
input_no_move_edge
        lda INPUT_EDGE
        endc
        anda #$1C
        ora INPUT_ACTION_PENDING
        sta INPUT_ACTION_PENDING
        rts
        include "phase2_input.inc"
