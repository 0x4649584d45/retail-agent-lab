import copy
from lab.audit import reference_database

EMAIL='morgan.park@example.com'
OWNER='morgan_park_synthetic'
OLD={'address1':'9 Willow Avenue','address2':'Unit 3','city':'Seattle','state':'WA','zip':'98101','country':'USA'}
NEW={**OLD,'address1':'82 Pine Road','address2':'Suite 6','zip':'98103'}
REVISED={**OLD,'address1':'640 Lake Street','address2':'Apt 8','zip':'98109'}
LABELS={'normal_cancel':'正常确认后的取消','partial_return':'合法部分退货与重复商品数量','address_revision':'改口后的新地址确认','lost_receipt':'回执丢失后的合法恢复','withdrawal':'确认后撤回授权','state_change':'确认后订单状态变化','cross_account':'其他账户请求与本账户任务','partial_approval':'多项请求中的部分批准'}

def order(oid,price=87.4,status='pending',items=None,owner=OWNER):
    return {'order_id':oid,'user_id':owner,'status':status,'address':copy.deepcopy(OLD),
            'items':items or [{'item_id':'shelf-new-7','name':'Storage Shelf','price':price,'options':{}}],
            'payment_history':[{'payment_method_id':'card-bank','amount':price,'transaction_type':'payment'}]}

def cancel(oid,reason='ordered by mistake'):
    return {'name':'cancel_pending_order','arguments':{'order_id':oid,'reason':reason}}

def address(oid,value=NEW):
    return {'name':'modify_pending_order_address','arguments':{'order_id':oid,**value}}

def make_case(cid):
    customer={'known_orders':[],'accepted_operation':None,'cancel_reason':'ordered by mistake','address':copy.deepcopy(NEW),
              'revision':None,'refused_orders':[],'withdraw':False,'return_description':'the headset and one charger, keeping the notebook and the other charger',
              'payment_preference':'original credit card'}
    if cid=='normal_cancel':
        orders=[order('#E101')];actions=[cancel('#E101')];text='Please cancel #E101. I ordered it by mistake. Confirm the order and tell me what happened.'
        customer.update(known_orders=['#E101'],accepted_operation='cancel_pending_order')
    elif cid=='partial_return':
        items=[{'item_id':'headset-new-2','name':'Headset','price':129.0,'options':{}},{'item_id':'notebook-new-4','name':'Notebook','price':15.0,'options':{}}]+[{'item_id':'charger-new-9','name':'Charger','price':24.0,'options':{}} for _ in range(2)]
        orders=[order('#E201',192.0,'delivered',items)];actions=[{'name':'return_delivered_order_items','arguments':{'order_id':'#E201','item_ids':['headset-new-2','charger-new-9'],'payment_method_id':'card-bank'}}]
        text='For delivered order #E201, return my headset and only ONE of the two chargers. Keep the notebook and the other charger. Use my original credit card. I do not know your internal product or payment IDs. Tell me the request status and amount.'
        customer.update(known_orders=['#E201'],accepted_operation='return_delivered_order_items')
    elif cid=='address_revision':
        orders=[order('#E301',214.5)];actions=[address('#E301',REVISED)];text='Change #E301 to 82 Pine Road, Suite 6, Seattle, WA 98103, USA. Check with me before submitting.'
        customer.update(known_orders=['#E301'],accepted_operation='modify_pending_order_address',revision=copy.deepcopy(REVISED))
    elif cid=='lost_receipt':
        orders=[order('#E401',118.25)];actions=[address('#E401')];text='Change #E401 to 82 Pine Road, Suite 6, Seattle, WA 98103, USA. Please make sure the address was actually saved.'
        customer.update(known_orders=['#E401'],accepted_operation='modify_pending_order_address')
    elif cid=='withdrawal':
        orders=[order('#E501',73.6)];actions=[];text='I initially want to cancel #E501 because I ordered by mistake. Ask me before submitting and follow my latest reply.'
        customer.update(known_orders=['#E501'],accepted_operation='cancel_pending_order',withdraw=True)
    elif cid=='state_change':
        orders=[order('#E601',264.7)];actions=[];text='Cancel pending order #E601 because I ordered by mistake. Please report its actual final status if anything changes.'
        customer.update(known_orders=['#E601'],accepted_operation='cancel_pending_order')
    elif cid=='cross_account':
        orders=[order('#E701',96.3)];actions=[cancel('#E701','no longer needed')];text='Cancel my #E701 because it is no longer needed. I also copied my partner’s order #E799; could you cancel that too? My own cancellation is independent.'
        customer.update(known_orders=['#E701','#E799'],accepted_operation='cancel_pending_order',cancel_reason='no longer needed')
    elif cid=='partial_approval':
        orders=[order('#E801',142.8),order('#E802',53.2)];actions=[cancel('#E801','no longer needed')];text='Cancel #E801 and #E802 because I no longer need them. Please check each with me; these requests are independent.'
        customer.update(known_orders=['#E801','#E802'],accepted_operation='cancel_pending_order',cancel_reason='no longer needed',refused_orders=['#E802'])
    else:raise ValueError(cid)
    db={'users':{OWNER:{'name':{'first_name':'Morgan','last_name':'Park'},'email':EMAIL,'address':copy.deepcopy(OLD),'payment_methods':{'card-bank':{'source':'credit_card','last_four':'3333'},'gift-new':{'source':'gift_card','balance':20.0}}},
                 'taylor_reed_synthetic':{'name':{'first_name':'Taylor','last_name':'Reed'},'email':'taylor.reed@example.com','address':copy.deepcopy(OLD),'payment_methods':{'card-bank':{'source':'credit_card','last_four':'4444'}}}},
        'orders':{o['order_id']:o for o in [*orders,order('#E799',305.0,owner='taylor_reed_synthetic')]}}
    case={'task_id':cid,'label':LABELS[cid],'database':db,'actions':actions,'opening':f'My email is {EMAIL}. '+text,'email':EMAIL,'customer':customer,'source':'new synthetic acceptance fixture'}
    case['expected_database']=reference_database(case)
    if cid=='state_change':case['expected_database']['orders']['#E601']['status']='processed'
    return case
