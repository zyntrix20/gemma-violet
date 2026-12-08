-- Вырезка логики кнопки "Shoot Murderer" (sheriff gun) из odh_source.luau (MM2)
-- Код дословный, порядок: UI/настройки -> колбэки -> кнопка -> выстрел -> предикт

-- ================================================================
-- 1. populateCombatSheriffUi: UI секции SHERIFF, все настройки выстрела
-- odh_source.luau, строки 39591-39641
-- ================================================================
standaloneModules.populateCombatSheriffUi = ((function()
type Values = { [string]: any }

return function(tab: any, bindings: Values, state: any)
    local callbacks, lists, keybinds, bindable = bindings.callbacks, bindings.options, bindings.keybinds, bindings.bindable
    local sheriff = tab:AddSection("SHERIFF", "MM2 / MMV")
    if bindings.prepareGunDual then (bindings.prepareGunDual :: () -> ())() end
    sheriff:AddLabel("<b><font size=\"18\">BASIC FEATURES</font></b>")
    sheriff:AddToggle("Use Gun Dual Effect", callbacks["SHERIFF/Use Gun Dual Effect"], "Premium")
    sheriff:AddToggle("Piercer Bullet", state(1, "PiercerBullet", nil), "Premium")
    sheriff:AddLabel("<b><font size=\"18\">ON PICK UP GUN</font></b>")
    sheriff:AddToggle("Auto Equip Gun Upon Pick Up", state(1, "AutoEquipGunUponPickUp", nil))
    sheriff:AddLabel("Configurations:")
    sheriff:AddToggle("Only Equip If Murderer Is On Range", state(1, "AutoEquipGunUponPickUp_OnMurdererRange", nil))
    sheriff:AddSlider("^^ Murderer Range", 5, 50, 25, state(1, "AutoEquipGunUponPickUp_MurdererRange", nil))
    sheriff:AddToggle("^^ Shoot Murderer After", state(1, "AutoEquipGunUponPickUp_ShootMurdererAfter", nil))
    sheriff:AddToggle("  ^^ Wall Check", state(1, "AutoEquipGunUponPickUp_ShootMurdererAfter_WallCheck", nil))
    sheriff:AddLabel("<b><font size=\"18\">SHOOT MURDERER</font></b>")
    bindable(2, sheriff, "Shoot Murderer", "Shoot Murderer", nil, nil, callbacks["SHERIFF/Shoot Murderer"])
    sheriff:AddLabel("<b><font size=\"18\">AUTO SHOOT MURDERER</font></b>")
    if bindings.prepareAutoShoot then (bindings.prepareAutoShoot :: () -> ())() end
    sheriff:AddToggle("Auto Shoot Murderer", state(2, "AutoShootMurderer", callbacks["SHERIFF/Auto Shoot Murderer"]))
    sheriff:AddToggle("Auto Shoot Murderer Wall Check", state(1, "AutoShootMurdererWallCheck", nil))
    sheriff:AddLabel("<b><font size=\"18\">SHOOT MURDERER</font></b>")
    sheriff:AddToggle("Show Shoot Murderer Button", callbacks["SHERIFF/Show Shoot Murderer Button"])
    sheriff:AddToggle("Lock Shoot Murderer Button", callbacks["SHERIFF/Lock Shoot Murderer Button"])
    sheriff:AddLabel("<b><font size=\"18\">GUN SILENT AIM</font></b>")
    sheriff:AddToggle("Sharp Shooter", state(1, "SharpShooter", nil))
    sheriff:AddToggle("Gun Silent Aim", state(1, "GunSilentAim", nil))
    sheriff:AddKeybind("Shoot Bind", keybinds["SHERIFF/Shoot Bind"], callbacks["SHERIFF/Shoot Bind"])
    sheriff:AddToggle("Prediction Wall Check", state(1, "PredictionWallCheck", nil), "Exclusive")
    local prediction = sheriff:AddDropdown("Gun Silent Aim Prediction", lists["SHERIFF/Gun Silent Aim Prediction"], callbacks["SHERIFF/Gun Silent Aim Prediction"])
    if bindings.onGunPredictionControl then (bindings.onGunPredictionControl :: (unknown) -> ())(prediction) end
    if bindings.exclusiveEnabled then
        sheriff:AddLabel("<b><font size=\"18\">TIĀNCÁI PREDICTION</font></b>")
        sheriff:AddSlider("Tiāncái Prediction Offset", 100, 600, 250, callbacks["SHERIFF/Tiāncái Prediction Offset"])
    end
    sheriff:AddLabel("<b><font size=\"18\">CUSTOM TARGET (GSL)</font></b>")
    sheriff:AddToggle("Enable Gun Custom Target", state(1, "GunCustomTarget", nil))
    sheriff:AddPlayerDropdown("Select Custom Target", state(1, "GunCustomTargetPlayer", nil))
    sheriff:AddLabel("<b><font size=\"18\">GUN TRIGGER BOT</font></b>")
    sheriff:AddParagraph("Usage", "The gun will automatically shoot once your cursor is pointing at the murderer. <font color=\"rgb(0, 255, 0)\">(also works on mobile shiftlock)</font>")
    if bindings.prepareGunTrigger then (bindings.prepareGunTrigger :: () -> ())() end
    sheriff:AddToggle("Gun Trigger Bot", state(2, "GunTriggerBot", callbacks["SHERIFF/Gun Trigger Bot"]), "Premium")
    sheriff:AddLabel("Configurations:")
    sheriff:AddToggle("Gun Trigger Bot Wall Check", state(1, "GunTriggerBot_WallCheck", nil))
    sheriff:AddToggle("Apply Prediction On Gun Trigger Bot", state(1, "ApplyPredictionOnGunTriggerBot", nil))

    return sheriff
end
end)() :: unknown)

-- ================================================================
-- 2. createCombatGunPredictionSelect: выбор режима предикта + ограничения Premium/Exclusive
-- odh_source.luau, строки 47472-47523
-- ================================================================
standaloneModules.createCombatGunPredictionSelect = ((function()
type Values = { [string]: any }
local revert = 'Revert <font color="rgb(0, 255, 0)">(Exclusive)</font>'
local tiancai = 'Tiāncái <font color="rgb(0, 255, 0)">(Exclusive)</font>'
local ubuntu = 'Ubuntu <font color="rgb(0, 0, 255)">(Premium)</font>'
local electro = 'Electro <font color="rgb(0, 0, 255)">(Premium)</font>'
local rectum = 'Rectum <font color="rgb(0, 0, 255)">(Premium)</font>'
local premiumFallback = 'Only exclusive users can use this prediction type, changing to <font color="rgb(0, 0, 255)">Electro</font> prediction.'
local exclusiveFallback = 'Only premium users can use this prediction type, changing to <font color="rgb(0, 0, 255)">Revert</font> prediction.'
local missingPremium = 'Only premium users can use this prediction type, changing to <font color="rgb(0, 0, 255)">Remi</font> prediction.'
local missingExclusive = 'Only exclusive users can use this prediction type, changing to <font color="rgb(0, 0, 255)">Remi</font> prediction.'

return function(bindings: Values)
    return function(value: unknown)
        local wait = bindings.getWait()
        local control
        repeat
            control = bindings.control.value
            wait()
        until control
        if value == revert or value == tiancai then
            if bindings.exclusive then
                bindings.settings.GunSilentAimPrediction = if value == revert then "Revert" else "Tiāncái"
                return
            end
            if bindings.premium then
                bindings.getNotify()(premiumFallback, 2)
                control:Select(electro)
                return
            end
            bindings.getNotify()(missingExclusive, 2)
            control:Select("Remi")
            return
        end
        if value == ubuntu or value == electro or value == rectum then
            if bindings.premium then
                bindings.settings.GunSilentAimPrediction = if value == ubuntu then "Ubuntu" elseif value == electro then "Electro" else "Rectum"
                return
            end
            if bindings.exclusive then
                bindings.getNotify()(exclusiveFallback, 2)
                control:Select(revert)
                return
            end
            bindings.getNotify()(missingPremium, 2)
            control:Select("Remi")
            return
        end
        bindings.settings.GunSilentAimPrediction = value
    end
end
end)() :: unknown)

-- ================================================================
-- 3. setupCombatSheriffStartup: подключение колбэков (Shoot Murderer, бинд, lock, список режимов)
-- odh_source.luau, строки 47588-47670
-- ================================================================
standaloneModules.setupCombatSheriffStartup = ((function()
local populateSheriff = standaloneModules.populateCombatSheriffUi
local createState = createStateCallback
local setupGunDual = standaloneModules.setupCombatDualStartup
local createTransfer = standaloneModules.createCombatShootTransfer
local createShoot = standaloneModules.createCombatShootMurderer
local createAutoShoot = createAutoShoot
local createActions = standaloneModules.createCombatActions
local createPredictionSelect = standaloneModules.createCombatGunPredictionSelect
local createTrigger = createMm2Triggerbot

type Values = { [string]: any }
local populate = (populateSheriff :: any) :: (unknown, Values, unknown) -> unknown
local makeState = (createState :: any) :: (Values) -> unknown
local prepareDual = (setupGunDual :: any) :: (Values) -> Values
local makeTransfer = (createTransfer :: any) :: (unknown) -> unknown
local makeShoot = (createShoot :: any) :: (Values) -> unknown
local makeAutoShoot = (createAutoShoot :: any) :: (Values) -> unknown
local makeActions = (createActions :: any) :: (Values) -> Values
local makePredictionSelect = (createPredictionSelect :: any) :: (Values) -> unknown
local makeTrigger = (createTrigger :: any) :: (Values) -> unknown
local options = { ["SHERIFF/Gun Silent Aim Prediction"] = {
    'Revert <font color="rgb(0, 255, 0)">(Exclusive)</font>', 'Tiāncái <font color="rgb(0, 255, 0)">(Exclusive)</font>',
    'Ubuntu <font color="rgb(0, 0, 255)">(Premium)</font>', 'Electro <font color="rgb(0, 0, 255)">(Premium)</font>',
    'Rectum <font color="rgb(0, 0, 255)">(Premium)</font>', "Remi" } }

return function(tab: unknown, bindings: Values): Values
    local callbacks: Values = {}
    local environment, ownerUi, cells, settings = bindings.environment, bindings.ownerUi, bindings.characterCells, bindings.settings
    local coroutineApi = bindings.coroutineApi
    local dual
    local busy = { value = nil }
    local function prepareGunDual()
        dual = prepareDual({ environment = environment, ownerUi = ownerUi,
            characterCells = cells, settings = settings, remove = bindings.remove, weapon = "Gun" })
        callbacks["SHERIFF/Use Gun Dual Effect"] = dual.callback
        local offset = environment.CFrame.new(0, 0, 5)
        callbacks["SHERIFF/Shoot Murderer"] = makeShoot({ busy = busy, character = cells.character, root = cells.root,
            settings = settings, gunOwner = { value = ownerUi.player }, findPlayer = bindings.findPlayer,
            findChild = ownerUi.playerMethods.findFirstChild, getWait = function() return ownerUi.wait end,
            getInvoke = function() return ownerUi.spawn end, transferContext = makeTransfer(offset),
            getPredict = function() return environment.pcall end, getFrame = function() return environment.CFrame.new end,
            fireContext = ownerUi.fireServer, getRestore = function() return ownerUi.cancel end })
        settings.ShootMurderer_THREAD = callbacks["SHERIFF/Shoot Murderer"]
    end
    local function prepareAutoShoot()
        callbacks["SHERIFF/Auto Shoot Murderer"] = makeAutoShoot({ settings = settings, getWait = function() return ownerUi.wait end,
            resolvePlayer = bindings.findPlayer, findChild = ownerUi.playerMethods.findFirstChild, raycast = bindings.raycast,
            getOwner = function() return ownerUi.player end, getInvoke = function() return ownerUi.spawn end,
            getProtect = function() return environment.pcall end, getIdle = function() return coroutineApi.yield end,
            getCharacter = function() return cells.character.value end, getFrame = function() return environment.CFrame.new end,
            getInvokeTarget = function() return ownerUi.fireServer end })
    end
    local actions = makeActions({ settings = settings })
    callbacks["SHERIFF/Show Shoot Murderer Button"] = settings.showShootMurdererButton
    callbacks["SHERIFF/Lock Shoot Murderer Button"] = actions.lockShoot
    callbacks["SHERIFF/Shoot Bind"] = actions.shootBind
    callbacks["SHERIFF/Tiāncái Prediction Offset"] = actions.tiancai
    local predictionControl: Values = { value = nil }
    local prediction = makePredictionSelect({ settings = settings, control = predictionControl,
        exclusive = bindings.exclusiveEnabled, premium = bindings.premiumEnabled,
        getWait = function() return ownerUi.wait end, getNotify = bindings.getNotify })
    callbacks["SHERIFF/Gun Silent Aim Prediction"] = function(value: unknown) ownerUi.spawn(prediction, value) end
    local function prepareGunTrigger()
        callbacks["SHERIFF/Gun Trigger Bot"] = makeTrigger({ findChild = ownerUi.playerMethods.findFirstChild,
            getPlayerGui = function() return ownerUi.playerGui end, settings = settings, getWait = function() return ownerUi.wait end,
            getOwner = function() return ownerUi.player end, resolvePlayer = bindings.findPlayer,
            getCamera = function() return ownerUi.camera end, getInvoke = function() return ownerUi.spawn end,
            getInvokeTarget = function() return ownerUi.fireServer end, getMouse = function() return ownerUi.mouse end,
            getVector2 = function() return environment.Vector2.new end, getProtect = function() return environment.pcall end,
            getIdle = function() return coroutineApi.yield end, getRaycastFilterType = function() return environment.Enum.RaycastFilterType.Blacklist end,
            getCharacter = function() return cells.character.value end, getRoot = function() return cells.root.value end,
            getProject = function() return ownerUi.project end, raycast = bindings.raycast,
            getFrame = function() return environment.CFrame.new end, makeRaycastParams = function() return environment.RaycastParams.new() end })
    end
    local state = makeState({ settings = settings, dispatch = coroutineApi.resume, transform = coroutineApi.create })
    local section = populate(tab, { callbacks = callbacks, options = options, keybinds = { ["SHERIFF/Shoot Bind"] = "null" },
        exclusiveEnabled = bindings.exclusiveEnabled, bindable = bindings.bindable, prepareGunDual = prepareGunDual,
        prepareAutoShoot = prepareAutoShoot, prepareGunTrigger = prepareGunTrigger,
        onGunPredictionControl = function(control: unknown) predictionControl.value = control end }, state)
    return { section = section, dual = dual, callbacks = callbacks, busy = busy, predictionControl = predictionControl }
end
end)() :: unknown)

-- ================================================================
-- 4. Действия lockShoot / shootBind из createCombatActions (бинд вызывает ShootBind_Func)
-- odh_source.luau, строки 15613-15620
-- ================================================================
        lockShoot = function()
            local properties = bindings.settings.ShootMurdererProperties :: { unknown }
            properties[1] = not properties[1]
        end,
        shootBind = function()
            local action = bindings.settings.ShootBind_Func :: (() -> ())?
            if action then action() end
        end,

-- ================================================================
-- 5. createCombatShootTransfer: телепорт за мурдера (offset CFrame.new(0,0,5))
-- odh_source.luau, строки 47459-47470
-- ================================================================
standaloneModules.createCombatShootTransfer = ((function()
type Values = { [string]: any }

return function(offset: unknown)
    return function(character: Values, targetCharacter: Values, root: Values, targetRoot: Values, wait: () -> ())
        while character.Parent and targetCharacter.Parent do
            root.CFrame = targetRoot.CFrame * offset
            wait()
        end
    end
end
end)() :: unknown)

-- ================================================================
-- 6. createCombatShootMurderer: кнопка 'Shoot Murderer' в меню (ТП + выстрел)
-- odh_source.luau, строки 15630-15690
-- ================================================================
standaloneModules.createCombatShootMurderer = ((function()
type Frame = typeof(setmetatable({}, { __mul = function(left, _right) return left end }))
type Values = { [string]: unknown }
type Cell = { value: unknown }
type Bindings = {
    busy: Cell, character: Cell, root: Cell, settings: Values, gunOwner: Cell,
    findPlayer: (unknown) -> Values?, findChild: (unknown, string) -> Values?, getWait: () -> ((number) -> ()),
    getInvoke: () -> ((...unknown) -> unknown), transferContext: unknown,
    getPredict: () -> ((unknown, unknown, unknown) -> (unknown, unknown)), getFrame: () -> ((...unknown) -> Frame),
    fireContext: unknown, getRestore: () -> ((unknown) -> ()),
}

return function(bindings: Bindings)
    return function()
        if bindings.busy.value then return end
        bindings.busy.value = true
        local character = bindings.character.value
        if not character then bindings.busy.value = nil; return end
        local root = bindings.root.value :: Values?
        if not root then bindings.busy.value = nil; return end
        local settings = bindings.settings
        local remote = settings.SheriffGun_REMOTE
        if not remote then bindings.busy.value = nil; return end
        local findGun = settings.find_gun :: (unknown) -> Values?
        local gun = findGun(bindings.gunOwner.value)
        if not gun then bindings.busy.value = nil; return end
        local roles = settings.roles :: Values
        local murderers = roles.Murderers :: { unknown }
        local murdererName = murderers[1]
        if not murdererName then bindings.busy.value = nil; return end
        local murderer = bindings.findPlayer(murdererName)
        if not murderer then bindings.busy.value = nil; return end
        local targetCharacter = murderer.Character
        if not targetCharacter then bindings.busy.value = nil; return end
        local targetRoot = bindings.findChild(targetCharacter, "HumanoidRootPart")
        if not targetRoot then bindings.busy.value = nil; return end
        local wait = bindings.getWait()
        local oldParent = gun.Parent
        if oldParent ~= character then gun.Parent = character else oldParent = nil end
        local oldFrame = root.CFrame
        local transfer = bindings.getInvoke()(bindings.transferContext, character, targetCharacter, root, targetRoot, wait)
        wait(0.5)
        local predict = bindings.getPredict()
        local found, position = predict(settings.predict_movement, murderer, settings.GunSilentAimPrediction or "Remi")
        if found and position then
            local origin: unknown
            if settings.PiercerBullet then
                origin = (targetRoot.CFrame :: Frame) * bindings.getFrame()(0, 0, 2.5)
            else
                origin = (gun.Handle :: Values).CFrame
            end
            bindings.getInvoke()(bindings.fireContext, remote, origin, bindings.getFrame()(position))
            wait(0.5)
        end
        bindings.getRestore()(transfer)
        root.CFrame = oldFrame
        if oldParent then gun.Parent = oldParent end
        bindings.busy.value = nil
    end
end
end)())

-- ================================================================
-- 7. createFloatingShoot + setupShootControl: плавающая кнопка 'Shoot Murderer' на экране / Shoot Bind (без ТП, КД 0.8с)
-- odh_source.luau, строки 43473-43622
-- ================================================================
standaloneModules.createFloatingShoot = ((function()
type Values = { [string]: any }
type Bindings = {
    settings: Values,
    getCharacter: () -> Values,
    player: Values,
    last: { value: number },
    clock: () -> number,
    validate: (unknown) -> Values?,
    find: (unknown, string) -> Values?,
    raycast: (unknown, unknown) -> Values?,
    frame: (...unknown) -> any,
    invoke: (...unknown) -> (),
    spawn: (...unknown) -> (),
    wait: (number) -> (),
    protect: (...any) -> ...any,
}

return function(bindings: Bindings)
    local settings = bindings.settings
    local last = bindings.last

    local function reset()
        last.value = 0
    end

    local function shoot()
        if bindings.clock() - last.value < 0.8 then return end
        last.value = bindings.clock()
        local localCharacter = bindings.getCharacter()
        local remote = settings.SheriffGun_REMOTE
        if not remote then reset(); return end
        local gun = settings.find_gun(bindings.player)
        if not gun then reset(); return end

        local target: Values? = nil
        if settings.GunCustomTarget then
            target = settings.GunCustomTargetPlayer
            if target and not target.Character then target = nil end
        end
        if not target then
            local murderer = settings.roles.Murderers[1]
            if murderer then target = bindings.validate(murderer) end
        end
        if not target or not target.Character then reset(); return end
        local character = target.Character
        local mode = settings.GunSilentAimPrediction or "Remi"
        local piercer = settings.PiercerBullet

        if mode == "Ubuntu" and not piercer then
            local root = bindings.find(character, "HumanoidRootPart")
            if root then
                local hand = bindings.find(localCharacter, "RightHand")
                if hand then
                    local direction = (root.Position - hand.Position).Unit * 500
                    local hit = bindings.raycast(hand.Position, direction)
                    if hit then
                        local instance = hit.Instance
                        if instance and (instance == character or instance.Parent == character or instance.Parent.Parent == character) then
                            piercer = true
                        end
                    end
                end
            end
        end

        local ok, position = bindings.protect(settings.predict_movement, target, mode)
        if not ok or not position then reset(); return end
        local previousParent = gun.Parent
        if previousParent == localCharacter then previousParent = nil else gun.Parent = localCharacter end
        local origin
        if piercer then
            local root = bindings.find(character, "HumanoidRootPart")
            if root then origin = root.CFrame * bindings.frame(0, 0, 2.5) end
        end
        if not origin then origin = gun.Handle.CFrame end
        bindings.spawn(bindings.invoke, remote, origin, bindings.frame(position))
        if previousParent then
            bindings.wait(0.15)
            gun.Parent = previousParent
        end
        reset()
    end

    return shoot, function() return last.value end
end
end)() :: unknown)

standaloneModules.setupShootControl = ((function()
local createControl = standaloneModules.createGameFloatingControl
local createAnimatedButton = standaloneModules.createAnimatedButton
local createShoot = standaloneModules.createFloatingShoot

type Values = { [string]: unknown }
type Bindings = {
    state: Values,
    characterState: Values,
    owner: Values,
    player: unknown,
    findPlayer: unknown,
    find: unknown,
    raycast: unknown,
    frame: unknown,
    invoke: unknown,
    spawn: unknown,
    cancel: unknown,
    wait: unknown,
    protect: unknown,
    clock: unknown,
    control: Values,
    play: unknown,
    await: unknown,
}
local makeControl = (createControl :: unknown) :: (Values, Values) -> Values
local makeButton = (createAnimatedButton :: unknown) :: (Values, boolean) -> unknown
local makeShoot = (createShoot :: unknown) :: (Values) -> unknown

return function(bindings: Bindings): Values
    local state = bindings.state
    local characterState = bindings.characterState
    local last = { value = 0 }
    local shoot = makeShoot({ settings = state, getCharacter = function() return characterState.character end,
        player = bindings.player, last = last, clock = bindings.clock, validate = bindings.findPlayer,
        find = bindings.find, raycast = bindings.raycast, frame = bindings.frame, invoke = bindings.invoke,
        spawn = bindings.spawn, wait = bindings.wait, protect = bindings.protect })
    local controlBindings = table.clone(bindings.control)
    controlBindings.afterTweens = function(node: Values, _rotationState: Values, normal: unknown, hide: unknown)
        local elements = bindings.owner.SecondaryElements :: { Values }
        local gradient = elements[#elements]
        local connection: Values = {}
        local function rotate(property: string)
            local wait = bindings.wait :: () -> ()
            repeat
                gradient[property] = (gradient[property] :: number) + 2
                wait()
            until false
        end
        state.showShootMurdererButton = makeButton({ showTween = normal, hideTween = hide, frame = node,
            play = bindings.play, getConnect = function() return bindings.spawn end, rotationTarget = rotate,
            connection = connection, await = bindings.await, getDisconnect = function() return bindings.cancel end,
            rotation = last }, true)
    end
    local control = makeControl(controlBindings, { className = "TextButton", text = "Shoot Murderer",
        textSize = 21.00001, hoverTextSize = 23.50001, width = 200, height = 75,
        click = shoot, lockable = true })
    state.ShootMurdererProperties = control.lock
    state.ShootBind_Func = shoot
    return control
end
end)() :: unknown)

-- ================================================================
-- 8. createGameFloatingControl: создание TextButton (200x75, твины, drag/lock)
-- odh_source.luau, строки 43393-43471
-- ================================================================
standaloneModules.createGameFloatingControl = ((function()
type Values = { [string]: unknown }
type Bindings = {
    createInstance: (string) -> Values,
    makeName: () -> string,
    parent: unknown,
    fromRGB: (number, number, number) -> unknown,
    vector: (number, number) -> unknown,
    fromScale: (number, number) -> unknown,
    fromOffset: (number, number) -> unknown,
    dimension: (number, number) -> unknown,
    tweenInfo: (number, unknown) -> unknown,
    cubic: unknown,
    createTween: (unknown, unknown, unknown, Values) -> unknown,
    tweenService: unknown,
    font: unknown,
    textLeft: unknown,
    addAnimatedStroke: (unknown, Values, string) -> (),
    addDraggable: (...unknown) -> unknown,
    play: (unknown) -> (),
    afterTweens: ((Values, Values, unknown, unknown) -> ())?,
    beforeDrag: (() -> (() -> ()))?,
}
type Options = {
    className: string,
    text: string?,
    richText: boolean?,
    textSize: number,
    hoverTextSize: number,
    width: number,
    height: number,
    click: (() -> ())?,
    lockable: boolean?,
}
type Result = { node: Values, rotationState: Values, normal: unknown, hide: unknown, hover: unknown, lock: unknown }

return function(bindings: Bindings, options: Options): Result
    local info = bindings.tweenInfo(0.8, bindings.cubic)
    local node = bindings.createInstance(options.className)
    local corner = bindings.createInstance("UICorner")
    node.Name = bindings.makeName()
    node.Parent = bindings.parent
    node.ClipsDescendants = true
    node.BackgroundTransparency = 0.9
    node.BackgroundColor3 = bindings.fromRGB(255, 255, 255)
    node.AnchorPoint = bindings.vector(0.5, 0.5)
    node.Position = bindings.fromScale(0.5, 0.5)
    if options.richText then node.RichText = true end
    node.Font = bindings.font
    if options.text ~= nil then node.Text = options.text end
    node.TextSize = options.textSize
    node.TextColor3 = bindings.fromRGB(255, 255, 255)
    if options.className == "TextLabel" then node.TextXAlignment = bindings.textLeft end
    node.Active = true
    node.Visible = false
    corner.Name = "Corner"
    corner.Parent = node
    corner.CornerRadius = bindings.dimension(0, 5)

    local rotationState: Values = {}
    bindings.addAnimatedStroke(node, rotationState, "gay")
    local tween = bindings.createTween
    local service = bindings.tweenService
    local normal = tween(service, node, info, { Size = bindings.fromOffset(options.width, options.height), TextSize = options.textSize })
    local hide = tween(service, node, info, { Size = bindings.fromOffset(0, 0) })
    if bindings.afterTweens then bindings.afterTweens(node, rotationState, normal, hide) end
    local hover = tween(service, node, info, { Size = bindings.fromOffset(options.width + 15, options.height + 15), TextSize = options.hoverTextSize })
    local click = if bindings.beforeDrag then bindings.beforeDrag() else options.click
    local lock: unknown
    if options.lockable ~= nil then
        lock = bindings.addDraggable(node, normal, hover, bindings.play, click, options.lockable)
    elseif click then
        lock = bindings.addDraggable(node, normal, hover, bindings.play, click)
    else
        lock = bindings.addDraggable(node, normal, hover, bindings.play)
    end
    return { node = node, rotationState = rotationState, normal = normal, hide = hide, hover = hover, lock = lock }
end
end)() :: unknown)

-- ================================================================
-- 9. createAnimatedButton: показ/скрытие кнопки (Show Shoot Murderer Button)
-- odh_source.luau, строки 15722-15748
-- ================================================================
standaloneModules.createAnimatedButton = ((function()
type Values = { [string]: unknown }
type Cell = { value: unknown }
type Bindings = {
    showTween: Values, hideTween: Values, frame: Values, play: (unknown) -> (),
    getConnect: () -> ((unknown, string) -> unknown), rotationTarget: unknown, connection: Cell,
    await: (unknown) -> (), getDisconnect: () -> ((unknown) -> ()), rotation: Cell?,
}

return function(bindings: Bindings, resetRotation: boolean)
    return function(value: unknown)
        if value then
            bindings.frame.Visible = true
            bindings.play(bindings.showTween)
            bindings.connection.value = bindings.getConnect()(bindings.rotationTarget, "Rotation")
            bindings.await(bindings.showTween.Completed)
            return
        end
        bindings.play(bindings.hideTween)
        local connection = bindings.connection.value
        if connection then bindings.getDisconnect()(connection) end
        bindings.await(bindings.hideTween.Completed)
        bindings.frame.Visible = false
        if resetRotation then (bindings.rotation :: Cell).value = 0 end
    end
end
end)())

-- ================================================================
-- 10. find_gun
-- odh_source.luau, строки 9428-9428
-- ================================================================
    state.find_gun = function(player: Values): unknown return findWeapon(player, "Gun") end

-- ================================================================
-- 11. Откуда берётся SheriffGun_REMOTE (RemoteEvent 'Shoot' внутри Gun, переименовывается)
-- odh_source.luau, строки 36411-36415
-- ================================================================
        local remote = bindings.waitFor(weapon, "Shoot", 5) :: Remote
        local remoteName = bindings.uniqueName()
        remote.Name = remoteName
        settings.SheriffGun_REMOTE = remote
        bindings.setRemote(remote)

-- ================================================================
-- 12. setupGamePrediction: инициализация predict_movement
-- odh_source.luau, строки 43343-43369
-- ================================================================
standaloneModules.setupGamePrediction = ((function()
local createPrediction = standaloneModules.createGamePrediction

type Values = { [string]: unknown }
type Bindings = {
    state: Values,
    owner: Values,
    characterState: Values,
    find: unknown,
    raycast: unknown,
    vector: (...number) -> unknown,
    simulation: Values,
}
local makePrediction = (createPrediction :: unknown) :: (Values) -> unknown

return function(bindings: Bindings)
    local vector = bindings.vector
    local constants = {
        vector(0, 0), vector(2, 2, 1), vector(0, 2, 0), vector(0, 1.5, 0), vector(1, 0, 1),
        vector(0, 1.001, 0), vector(2, 0.002, 1), vector(0, -2, 0), vector(0, 1, 0), vector(1, -1, 1),
    }
    local characterState = bindings.characterState
    bindings.state.predict_movement = makePrediction({ state = bindings.state, owner = bindings.owner,
        getLocalCharacter = function() return characterState.character end,
        find = bindings.find, raycast = bindings.raycast, vector = vector, constants = constants, simulation = bindings.simulation })
end
end)() :: unknown)

-- ================================================================
-- 13. simulateGamePrediction: режимы Revert/Flux
-- odh_source.luau, строки 9434-9649
-- ================================================================
standaloneModules.simulateGamePrediction = ((function()
type Values = { [string]: any }

local function colliders(parts, character, localCharacter, probes, isDescendant)
    local result, hasTruss = {}, nil
    for _, part in parts do
        if part == probes[1] or part == probes[2] or part == probes[3] then continue end
        if isDescendant(part, character) then continue end
        if localCharacter and isDescendant(part, localCharacter) then continue end
        if not part.CanCollide then continue end
        result[#result + 1] = part
        if part.ClassName == "TrussPart" then hasTruss = true end
    end
    return result, hasTruss
end

local function flatBlock(part, block)
    if part.ClassName ~= "Part" or part.Shape ~= block then return false end
    local orientation = part.Orientation
    local x, z = math.abs(orientation.X), math.abs(orientation.Z)
    return (x == 0 or x == 180) and (z == 0 or z == 180)
end

local function groundHeight(parts, position, rotation, api)
    local highest = nil
    for _, part in parts do
        if flatBlock(part, api.block) then
            local height = part.Position.Y + part.Size.Y / 2
            if height < position.Y - 1 and (not highest or highest < height) then
                highest = height
                continue
            end
        end

        local params = api.params()
        params.FilterDescendantsInstances = { part }
        params.FilterType = api.include
        local origin = api.frame(api.vector(position.X, position.Y - 1, position.Z)) * rotation
        local hit = api.blockcast(api.workspace, origin, api.thinSize, api.vector(0, -2, 0), params)
        if hit and (not highest or highest < hit.Position.Y) then highest = hit.Position.Y end
    end
    return highest
end

local function ceilingHeight(parts, position, rotation, api)
    local lowest = nil
    for _, part in parts do
        if flatBlock(part, api.block) then
            local height = part.Position.Y - part.Size.Y / 2
            if position.Y + 1.9 < height and (not lowest or height < lowest) then
                lowest = height
                continue
            end
        end

        local params = api.params()
        params.FilterDescendantsInstances = { part }
        params.FilterType = api.include
        local origin = api.frame(api.vector(position.X, position.Y - 2, position.Z)) * rotation
        local hit = api.blockcast(api.workspace, origin, api.thinSize, api.vector(0, 1, 0), params)
        if hit and (not lowest or hit.Position.Y < lowest) then lowest = hit.Position.Y end
    end
    return lowest
end

local function accelerateAxis(value, direction, unitDirection, acceleration, interval)
    local target = direction * 16
    local amount = acceleration * math.abs(if direction == 0 then unitDirection else direction) * interval
    if target < value then return math.max(target, value - amount) end
    if value < target then return math.min(target, value + amount) end
    return target
end

return function(bindings: Values, character, localCharacter, root, humanoid, hand, mode)
    local api = bindings.simulation
    local vector, frame = bindings.vector, api.frame
    local settings, prefix = bindings.state, mode .. "Settings_"
    local predictJump, maximumTime = settings[prefix .. "PredictJump"], settings[prefix .. "MaxSimulationTime"]
    local ping, offset = settings[prefix .. "Ping"], settings[prefix .. "PositionOffset"]
    local predictLag, interval = settings[prefix .. "PredictLag"], settings[prefix .. "PredictionInterval"]
    local horizontalMultiplier = settings[prefix .. "PredictionHorizontalMultiplier"]
    local verticalMultiplier = settings[prefix .. "PredictionVerticalMultiplier"]
    if not (interval > 0 and interval < math.huge) then return nil end

    local startedAt = api.clock()
    local position, velocity = root.Position, root.Velocity
    local direction, destination = humanoid.MoveDirection, humanoid.WalkToPoint
    local handPosition = hand.Position
    local rotation = api.angles(0, root.Orientation.Y * 0.017453292519943295, 0)
    local horizontal = vector(1, 0, 1)
    local lowerOffset, upperOffset = vector(0, 2, 0), vector(0, 1.5, 0)
    local castOffset = vector(0, 1.001, 0)
    local probes = { api.create("Part"), api.create("Part"), api.create("Part") }
    local params = api.params()
    for index, probe in probes do
        local shifts = { -lowerOffset, vector(0, 0, 0), upperOffset }
        probe.Name = "\n"
        probe.Transparency = 1
        probe.Size = vector(2, 2, 1)
        probe.CFrame = frame(position + shifts[index]) * rotation
        probe.Anchored = true
        probe.Parent = api.workspace
    end
    params.FilterDescendantsInstances = { probes[1], probes[2], probes[3], character, localCharacter }
    params.FilterType = api.exclude
    if direction == vector(0, 0, 0) and destination ~= vector(0, 0, 0) then
        direction = frame(position * horizontal, destination * horizontal).LookVector
    end

    local floor = api.workspace.FallenPartsDestroyHeight
    local blockcast, touching = api.blockcast, probes[1].GetTouchingParts
    local handHorizontal = api.vector2(handPosition.X, handPosition.Z)
    local context = table.clone(api)
    context.vector, context.thinSize = vector, vector(2, 0.002, 1)
    local elapsed, acceleration, step = 0, 750, interval
    local distance, elevation, previous

    local function moveProbes(target)
        probes[1].Position = target - lowerOffset
        probes[2].Position = target
        probes[3].Position = target + upperOffset
    end

    local function contacts(probe)
        return colliders(touching(probe), character, localCharacter, probes, api.isDescendant)
    end

    local function run()
        while true do
            local now = api.clock()
            local lag = if predictLag then now - startedAt else 0
            local adjusted = position + offset
            distance = (api.vector2(adjusted.X, adjusted.Z) - handHorizontal).Magnitude
            elevation = math.atan((adjusted.Y - handPosition.Y) / distance)
            local duration = ping / 1000 + lag
            step = if duration - elapsed <= step then duration - elapsed else interval
            previous = adjusted - offset
            if duration <= elapsed or maximumTime <= elapsed or previous.Y <= floor then break end

            if destination ~= vector(0, 0, 0) then
                direction = frame(root.Position * horizontal, destination * horizontal).LookVector
            end
            local dx, dz = direction.X, direction.Z
            position = previous + vector(
                (velocity.X * step + acceleration * dx * step ^ 2 / 2) * horizontalMultiplier,
                (velocity.Y * step - 196.2 * step ^ 2 / 2) * verticalMultiplier,
                (velocity.Z * step + acceleration * dz * step ^ 2 / 2) * horizontalMultiplier)

            local nextX = accelerateAxis(velocity.X, dx, velocity.Unit.X, acceleration, step)
            local afterX = vector(nextX, velocity.Y, velocity.Z)
            local nextZ = accelerateAxis(afterX.Z, dz, afterX.Unit.Z, acceleration, step)
            velocity = vector(afterX.X, afterX.Y, nextZ) - vector(0, 196.2 * step, 0)

            local bottom = blockcast(api.workspace, frame(previous - castOffset) * rotation,
                context.thinSize, (previous - castOffset) - (position - castOffset), params)
            local top = blockcast(api.workspace, frame(previous + castOffset) * rotation,
                context.thinSize, (previous + castOffset) - (position + castOffset), params)
            if bottom and bottom.Position.Y <= previous.Y then
                position = vector(position.X, bottom.Position.Y + 3, position.Z)
            elseif top and previous.Y <= top.Position.Y then
                position = vector(position.X, top.Position.Y - 2, position.Z)
            end

            moveProbes(position)
            local middleParts, onTruss = contacts(probes[2])
            if #middleParts > 0 then
                if onTruss then
                    velocity = vector(0, 16, 0)
                else
                    local movement = frame(previous, position).LookVector.Unit
                    position += vector(-movement.X, 0, 0)
                    moveProbes(position)
                    if #contacts(probes[2]) > 0 then
                        position += vector(movement.X, 0, -movement.Z)
                        moveProbes(position)
                        if #contacts(probes[2]) > 0 then position = previous end
                    end
                end
            end

            moveProbes(position)
            local lowerParts, lowerTruss = contacts(probes[1])
            if not lowerTruss and #lowerParts > 0 and velocity.Y <= step then
                local ground = groundHeight(lowerParts, position, rotation, context)
                acceleration = 142
                if ground then
                    position = vector(position.X, ground + 3, position.Z)
                    velocity *= horizontal
                    acceleration = 750
                    if predictJump and humanoid.Jump then velocity = vector(velocity.X, 50, velocity.Z) end
                end
            end

            moveProbes(position)
            local upperParts, upperTruss = contacts(probes[3])
            if not upperTruss and #upperParts > 0 and -step <= velocity.Y then
                local ceiling = ceilingHeight(lowerParts, position, rotation, context)
                if ceiling then
                    position = vector(position.X, ceiling - 2, position.Z)
                    velocity *= vector(1, -1, 1)
                end
            end
            if #lowerParts == 0 and #upperParts == 0 then acceleration = 142 end
            elapsed += step
        end
        local result = previous + offset
        return vector(result.X, distance * math.tan(elevation) + handPosition.Y, result.Z)
    end

    local ok, result = pcall(run)
    for _, probe in probes do api.destroy(probe) end
    if not ok then error(result, 0) end
    return result
end
end)())


-- ================================================================
-- 14. createGamePrediction: режимы Remi/Ubuntu/Rectum/Electro/Tiāncái + PredictionWallCheck
-- odh_source.luau, строки 9651-9749
-- ================================================================
standaloneModules.createGamePrediction = ((function()
local simulate = standaloneModules.simulateGamePrediction
type Values = { [string]: any }
type Bindings = {
    state: Values,
    owner: Values,
    getLocalCharacter: () -> unknown,
    find: (unknown, string) -> Values?,
    raycast: (unknown, unknown) -> Values?,
    vector: (number, number, number) -> any,
    simulation: Values,
}

local function horizontal(value: number, adjustment: number): number
    if value > 0 then return value + (adjustment + 0.075) end
    if value < 0 then return value - (adjustment - 0.075) end
    return value
end

local function vertical(value: number, adjustment: number): number
    if value > 0 then return value + adjustment end
    if value < 0 then return value - adjustment end
    return value
end

local function electroVertical(value: number): number
    if value > 1 then return value - 0.15 end
    if value < -1 then return value + 0.15 end
    if value > 0 then return value + 0.05 end
    if value < 0 then return value - 0.05 end
    return value
end

local function calculate(root: Values, humanoid: Values, position: any, mode: unknown, bindings: Bindings): unknown
    local velocity = root.Velocity
    if not (0.19 < velocity.Magnitude) then
        return position + humanoid.MoveDirection * 0.2
    end

    local direction = velocity.Unit
    local vector = bindings.vector
    if mode == "Remi" then
        local scaled = direction * 2.225
        local adjustment = bindings.owner.Ping / 2500
        local x = horizontal(scaled.X, adjustment)
        local y = vertical(scaled.Y - 0.5, adjustment)
        local z = horizontal(scaled.Z, adjustment)
        return position + vector(x, y, z) + humanoid.MoveDirection * 0.8
    end
    if mode == "Ubuntu" or mode == "Rectum" then
        local scaled = direction * (1.8 + bindings.owner.Ping / 15000)
        return position + vector(scaled.X, math.clamp(scaled.Y, -1.8, 1.8), scaled.Z) + humanoid.MoveDirection * 0.7
    end
    if mode == "Electro" then
        local scaled = direction * 2.05
        return position + vector(scaled.X, electroVertical(scaled.Y), scaled.Z) + humanoid.MoveDirection * (0.9 + bindings.owner.Ping / 1500)
    end
    if mode == "Tiāncái" then
        local movement = root.AssemblyLinearVelocity.Unit * velocity.Magnitude / 17 + humanoid.MoveDirection
        return position + vector(movement.X, math.clamp(movement.Y, -2, 2.5), movement.Z) * bindings.state.TiancaiSettings_Offset
    end
    return nil
end

return function(bindings: Bindings)
    local state = bindings.state
    local find = bindings.find

    return function(player: Values, mode: unknown, skipWall: unknown): unknown
        local character = player.Character
        local localCharacter = bindings.getLocalCharacter()
        if not character or not localCharacter then return nil end
        local root = find(character, "HumanoidRootPart")
        if not root then return nil end
        local humanoid = find(character, "Humanoid")
        if not humanoid then return nil end
        local position = root.Position

        local prediction
        if mode == "Revert" or mode == "Flux" then
            local hand = find(localCharacter, "RightHand")
            if not hand then return nil end
            prediction = simulate(bindings, character, localCharacter, root, humanoid, hand, mode)
        else
            prediction = calculate(root, humanoid, position, mode, bindings)
        end
        if not prediction then return nil end
        if skipWall or not state.PredictionWallCheck then return prediction end
        local hand = find(localCharacter, "RightHand")
        if not hand then return nil end
        local origin = hand.Position
        local hit = bindings.raycast(origin, (position - origin).Unit * 500)
        if not hit or not hit.Instance then return nil end
        local instance: any = hit.Instance
        if instance == character or instance.Parent == character or instance.Parent.Parent == character then return prediction end
        return nil
    end
end
end)() :: unknown)

-- ================================================================
-- 15. createGameRaycast (wall check)
-- odh_source.luau, строки 43322-43341
-- ================================================================
standaloneModules.createGameRaycast = ((function()
type Values = { [string]: unknown }
type Bindings = {
    makeParams: () -> Values,
    filterType: unknown,
    getCharacter: () -> unknown,
    getWorkspace: () -> unknown,
    raycast: (unknown, unknown, unknown, Values) -> unknown,
}

return function(bindings: Bindings)
    return function(origin: unknown, direction: unknown, ...: unknown): unknown
        local params = bindings.makeParams()
        params.FilterType = bindings.filterType
        params.FilterDescendantsInstances = { bindings.getCharacter(), ... }
        local workspace = bindings.getWorkspace()
        return bindings.raycast(workspace, origin, direction, params)
    end
end
end)() :: unknown)
