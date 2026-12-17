; State advances only at transaction start; strip, door and HUD holds stay coherent.
doors_init
        ldx #DOOR_STATE
        clra
init_state_clear
        sta ,x+
        cmpx #$06C6
        blo init_state_clear
        ldx #OWNER_DOOR_A
        lda #$FF
init_cache
        sta ,x+
        cmpx #HUD_DIRTY_A
        blo init_cache
        ldd #$0FFF
        std HUD_DIRTY_A
        std HUD_DIRTY_B
        ldx #DOOR_STATE
        ldd #0
init_world
        std 20,x
        addd #36
        leax DOOR_STATE_BYTES,x
        cmpx #DOOR_STATE+12*DOOR_STATE_BYTES
        blo init_world
        clr SCROLL_DIR
        clr SCROLL_REMAINING
        lda #1
        sta SCROLL_SPEED_OPT
        clr STATE_TICK
        ldd #424
        std SCROLL_BYTE
        std OWNER_SCROLL_A
        std OWNER_SCROLL_B
        std FRONT_SCROLL
        clr INPUT_HELD
        clr INPUT_EDGE
        clr INPUT_OVERRIDE_EN
        clr INPUT_OVERRIDE_VAL
        clr INPUT_ACTION_PENDING
        clr ANIMATION_FREEZE
        lda #$FF
        sta LAST_ACTIVE_BASE
        lbsr input_init
        rts
doors_active
        ldd DRAW_SCROLL
        ifdef PHASE3
        addd #26
        else
        addd #12
        endc
        cmpd #432
        blo active_camera
        subd #432
active_camera
        clr ACTIVE_DOOR_BASE
active_divide
        cmpd #36
        blo active_done
        subd #36
        inc ACTIVE_DOOR_BASE
        bra active_divide
active_done
        lda ACTIVE_DOOR_BASE
        cmpa LAST_ACTIVE_BASE
        beq active_slots
        sta LAST_ACTIVE_BASE
        ldd #$0FFF
        std HUD_DIRTY_A
        std HUD_DIRTY_B
active_slots
        clr SLOT_INDEX
        ldy #VISIBLE_SLOT_RENDER
active_slot
        lda ACTIVE_DOOR_BASE
        adda SLOT_INDEX
        cmpa #12
        blo active_slot_index
        suba #12
active_slot_index
        sta ,y
        ldb #DOOR_STATE_BYTES
        mul
        ldx #DOOR_STATE
        leax d,x
        ldd 20,x
        subd DRAW_SCROLL
        bpl active_slot_x
        cmpd #$FFE8
        bge active_slot_x
        addd #432
active_slot_x
        clr 6,y
        tsta
        bpl active_slot_unclipped
        negb
        stb 6,y
        ldb #0
active_slot_unclipped
        addb #8
        stb 1,y
        lda #64
        sta 2,y
        lda #24
        sta 3,y
        lda #112
        sta 4,y
        lda 4,x
        bne active_slot_pose
        lda 15,x
active_slot_pose
        sta 5,y
        lda #24
        sta 7,y
active_slot_right
        lda 1,y
        adda #24
        cmpa #120
        blo active_slot_pointer
        lda #120
        suba 1,y
        sta 7,y
active_slot_pointer
        ifndef PHASE3
        lda 5,y
        ldb #8
        mul
        ldx #PHASE2_SPRITE_TABLE
        leax d,x
        lda ,x+
        sta 8,y
        ldd ,x
        std 9,y
        endc
        leay VISIBLE_SLOT_BYTES,y
        inc SLOT_INDEX
        lda SLOT_INDEX
        cmpa #3
        blo active_slot
        rts
doors_update
        ifdef PHASE3
        jmp doors_active
        else
        lbsr doors_active
        lda VBLANK_COUNT+1
        suba STATE_TICK
        sta STATE_ELAPSED
        lda VBLANK_COUNT+1
        sta STATE_TICK
        clr DOOR_INDEX
        ldx #DOOR_STATE
doors_tick
        stx DOOR_PTR
        tst ANIMATION_FREEZE
        lbne doors_next
        tst 1,x
        lbeq doors_next
        lda 6,x
        suba STATE_ELAPSED
        bls doors_expired
        sta 6,x
        lbra doors_next
doors_expired
        lda 1,x
        cmpa #4
        bne doors_not_warning
        inc 5,x
        lda 5,x
        ldy #warning_descent
        lda a,y
        sta 16,x
        lda #8
        sta 6,x
        lda 5,x
        cmpa #4
        lblo doors_next
        ; Bottom red box opens the shutter immediately; keep it until close.
        lda #1
        sta 1,x
        clr 5,x
        lda #1
        sta 15,x
        lbra doors_next
doors_not_warning
        cmpa #1
        bne doors_occupied
        inc 5,x
        ldb 5,x
        cmpb #6
        bhs doors_enter
        ldy #SHUTTER_OPENING_IDS
        lda b,y
        sta 15,x
        ldy #SHUTTER_OPENING_DURATIONS
        lda b,y
        sta 6,x
        bra doors_next
doors_enter
        lda #2
        sta 1,x
        lda #13
        sta 15,x
        lda DOOR_INDEX
        ldy #visitor_cycle
        lda a,y
        sta 4,x
        lda #30
        sta 6,x
        bra doors_next
doors_occupied
        cmpa #2
        bne doors_closing
        lda #3
        sta 1,x
        clr 5,x
        lda #7
        sta 15,x
        lda #2
        sta 6,x
        bra doors_next
doors_closing
        inc 5,x
        ldb 5,x
        cmpb #6
        bhs doors_closed
        ldy #SHUTTER_CLOSING_IDS
        lda b,y
        sta 15,x
        ldy #SHUTTER_CLOSING_DURATIONS
        lda b,y
        sta 6,x
        bra doors_next
doors_closed
        clr 1,x
        clr 4,x
        clr 15,x
        clr 16,x
doors_next
        ldx DOOR_PTR
        leax DOOR_STATE_BYTES,x
        inc DOOR_INDEX
        lda DOOR_INDEX
        cmpa #12
        lblo doors_tick
        lda #4
        sta INPUT_BIT
        clr SLOT_INDEX
doors_actions
        lda INPUT_ACTION_PENDING
        bita INPUT_BIT
        beq action_next
        lda ACTIVE_DOOR_BASE
        adda SLOT_INDEX
        cmpa #12
        blo action_index
        suba #12
action_index
        sta DOOR_INDEX
        ldb #DOOR_STATE_BYTES
        mul
        ldx #DOOR_STATE
        leax d,x
        lda #4
        sta 1,x
        clr 4,x
        clr 5,x
        clr 15,x
        lda #8
        sta 16,x
        sta 6,x
        lda 7,x
        eora #1
        sta 7,x
        pshs x
        lda DOOR_INDEX
        lsla
        ldx #hud_door_bits
        leax a,x
        ldd ,x
        ora HUD_DIRTY_A
        orb HUD_DIRTY_A+1
        std HUD_DIRTY_A
        ldd ,x
        ora HUD_DIRTY_B
        orb HUD_DIRTY_B+1
        std HUD_DIRTY_B
        puls x
action_next
        lsl INPUT_BIT
        inc SLOT_INDEX
        lda SLOT_INDEX
        cmpa #3
        blo doors_actions
        clr INPUT_ACTION_PENDING
        rts
        endc
visitor_cycle
        fcb 14,15,17,19,21,22,23,16,18,20,14,23
warning_descent
        fcb 8,14,18,20,22
hud_door_bits
        fdb $0001,$0002,$0004,$0008,$0010,$0020
        fdb $0040,$0080,$0100,$0200,$0400,$0800
